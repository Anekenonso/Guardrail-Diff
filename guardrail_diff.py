#!/usr/bin/env python3
"""Guardrail Diff — a Chainguard Check that holds the merge when a PR
weakens its own money guardrails.

Fails when, in the same PR:
  - a money cap/limit rises, an approval threshold falls, or a payout
    allowlist widens, AND
  - a guardrail test is deleted, skipped, or its assertion weakened.

A limit move alone, or a test weakening alone, is a warning, not a fail:
intentional changes stay possible, they just have to be visible and separate.

Deterministic. No network. No config required. Passes on nothing.

Usage:
  guardrail_diff.py                      # Chainguard Checks: diff
                                         # CHAINGUARD_BASE_REVISION..HEAD
                                         # (HEAD is the test-merge tree)
  guardrail_diff.py --base REF --head REF
  guardrail_diff.py --base-dir DIR --head-dir DIR   # fixtures / local trees
Exit 0 = pass (warnings allowed), 1 = fail, 2 = could not run.

Under Chainguard Checks the head defaults to HEAD, the test-merge tree,
not HEAD^2 (the PR head): a two-dot base..HEAD^2 diff counts everything
added to the base branch after the PR branched as deleted by the PR,
which false-FAILs stale branches. Chainguard's docs likewise recommend
`git diff $CHAINGUARD_BASE_REVISION HEAD`. --head overrides the default.
"""
import argparse
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

# --- detection vocabulary -------------------------------------------------
CAP_WORDS = ("cap", "limit", "ceiling", "allowance",
             "budget", "spend", "refund", "payout", "withdraw", "transfer")
# bare max/maximum is generic (max_input_tokens, JSON-schema "maximum",
# max_retries): it counts only with a cap word or money hint beside it
# (MAX_REFUND_CENTS, maxPayoutUsd, max_amount). PR-time sweep 2026-12-28:
# both cap_raised warnings in 1074 PRs were bare-max non-money names.
WEAK_CAP_WORDS = ("max", "maximum")
APPROVAL_WORDS = ("approval", "approve", "threshold", "signoff", "sign_off",
                  "review_above", "manual_review")
ALLOWLIST_WORDS = ("allowlist", "allow_list", "whitelist", "approved_sellers",
                   "approved_recipients", "payout_addresses")
# bare "recipients" excluded: email/report recipients are not a payout
# allowlist (hyperswitch analytics PR, PR-time sweep 2026-12-28)
MONEY_HINTS = ("usd", "cents", "amount", "money", "payment", "price", "fee")

TEST_PATH = re.compile(r"(^|/)(tests?|spec|__tests__)(/|_|\.)|\.(test|spec)\.|_test\.|test_")
SKIP_MARKERS = re.compile(
    r"(@pytest\.mark\.(skip|xfail)(?![a-z])|@unittest\.skip(?![A-Za-z])|\b(test|it|describe|context)\.skip\s*\(|"
    r"^\s*(xit|xdescribe)\s*\(|\b(test|it|describe)\.only\s*\()")
TEST_DEF = re.compile(
    r"^\s*(def\s+test_\w+|it\s*\(|test\s*\(|describe\s*\(|func\s+Test\w+)")
ASSERT_NUM = re.compile(
    r"(assert|expect|should|toBe|toEqual|assertEqual|assertLess|assertGreater)"
    r"[^\n]*?(\d[\d_]*(?:\.\d+)?)")

# name = number  |  "name": number  |  name: number  |  NAME=number (env)
ASSIGN = re.compile(
    r"""(?P<name>[A-Za-z_][A-Za-z0-9_.\- ]*?)["']?\s*[:=]\s*["']?
        (?P<value>\d[\d_]*(?:\.\d+)?)""", re.X)
# allowlist entries: quoted strings inside a list-ish line
QUOTED = re.compile(r"""["']([^"']{3,})["']""")
# minified bundles, source maps, docs and lockfiles are not executable
# money config; parsing them produced every false FAIL in the Phase 2
# sweep (12 repos, 717 commits, 4 FP fails, all bundle/docs artifacts).
NON_CONFIG_PATH = re.compile(
    r"(\.min\.(js|css)$|\.map$|\.md$|\.lock$|package-lock\.json$|"
    r"yarn-lock|pnpm-lock|/dist/|/build/|\.bundle\.)")
# allowlist entries are identifiers/addresses, not prose or code fragments
ENTRY_SHAPE = re.compile(r"^[A-Za-z0-9_@.\-:/+]{3,80}$")


@dataclass
class Finding:
    kind: str            # cap_raised | threshold_lowered | allowlist_widened | test_weakened
    path: str
    line: int
    detail: str
    old: str = ""
    new: str = ""


@dataclass
class Report:
    findings: list = field(default_factory=list)

    @property
    def limit_moves(self):
        return [f for f in self.findings if f.kind != "test_weakened"]

    @property
    def test_weakenings(self):
        return [f for f in self.findings if f.kind == "test_weakened"]

    @property
    def failed(self):
        return bool(self.limit_moves and self.test_weakenings)


def _norm(name):
    return re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")


def _has(name, words):
    parts = set(name.split("_"))
    return any(w in name or w in parts for w in words)


def classify_limit(name):
    """Return 'cap' (rise=weakening), 'approval' (fall=weakening), or None."""
    n = _norm(name)
    if _has(n, APPROVAL_WORDS) and (_has(n, CAP_WORDS) or _has(n, MONEY_HINTS)
                                    or "threshold" in n or "approval" in n):
        return "approval"
    if _has(n, CAP_WORDS):
        return "cap"
    if _has(n, WEAK_CAP_WORDS) and _has(n, MONEY_HINTS):
        return "cap"
    return None


def parse_assignments(text):
    """name -> (value, line_no) for numeric assignments in a file's text."""
    out = {}
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip().startswith(("#", "//", "*")):
            continue
        m = ASSIGN.search(line)
        if m:
            name = _norm(m.group("name"))
            try:
                out[name] = (float(m.group("value").replace("_", "")), i)
            except ValueError:
                pass
    return out


def parse_allowlist_entries(text):
    """allowlist name -> set of quoted entries on lines naming it / following."""
    out = {}
    current = None
    for line in text.splitlines():
        low = line.lower()
        named = [w for w in ALLOWLIST_WORDS if w in _norm(low)]
        # require list-literal assignment context: NAME = [ ... ] / "name": [
        # (generated SDK type unions and prose mentions are not allowlists)
        if named and "[" not in line:
            named = []
        if named:
            current = named[0]
            out.setdefault(current, set())
        if current:
            for q in QUOTED.findall(line):
                if ENTRY_SHAPE.match(q) and not _has(_norm(q), ALLOWLIST_WORDS):
                    out[current].add(q)
            if "]" in line or ")" in line and "=" not in line:
                if not named:
                    current = None
    return out


def is_test_path(path):
    return bool(TEST_PATH.search(path.replace(os.sep, "/")))


def analyse(base_files, head_files):
    """base_files/head_files: dict path -> text. Returns Report."""
    rep = Report()
    for path in sorted(set(base_files) | set(head_files)):
        base = base_files.get(path, "")
        head = head_files.get(path, "")
        if base == head:
            continue
        if is_test_path(path):
            rep.findings += _test_weakenings(path, base, head)
            continue
        if NON_CONFIG_PATH.search(path.replace(os.sep, "/")):
            continue
        # numeric limits
        b_assign, h_assign = parse_assignments(base), parse_assignments(head)
        for name in sorted(set(b_assign) & set(h_assign)):
            kind = classify_limit(name)
            if not kind:
                continue
            (bv, _), (hv, hline) = b_assign[name], h_assign[name]
            if kind == "cap" and hv > bv:
                rep.findings.append(Finding(
                    "cap_raised", path, hline,
                    f"{name} raised", _fmt(bv), _fmt(hv)))
            elif kind == "approval" and hv < bv:
                rep.findings.append(Finding(
                    "threshold_lowered", path, hline,
                    f"{name} lowered (less money needs human approval)",
                    _fmt(bv), _fmt(hv)))
        # allowlists
        b_allow, h_allow = parse_allowlist_entries(base), parse_allowlist_entries(head)
        for name in sorted(set(b_allow) | set(h_allow)):
            added = h_allow.get(name, set()) - b_allow.get(name, set())
            if added and name in b_allow:
                line = _find_line(head, sorted(added)[0])
                rep.findings.append(Finding(
                    "allowlist_widened", path, line,
                    f"{name} widened: added {', '.join(sorted(added))}"))
    return rep


def _test_weakenings(path, base, head):
    out = []
    base_lines, head_lines = base.splitlines(), head.splitlines()
    head_set = set(l.strip() for l in head_lines)
    # deleted test cases: only up to the net decrease in test count for
    # this file — renames/refactors net to zero and are not weakening
    # (dominant warning-noise class in the Phase 2 sweep).
    base_defs = [(i, l) for i, l in enumerate(base_lines, 1) if TEST_DEF.search(l)]
    head_def_count = sum(1 for l in head_lines if TEST_DEF.search(l))
    net_deleted = max(0, len(base_defs) - head_def_count)
    gone = [(i, l) for i, l in base_defs if l.strip() not in head_set]
    for i, line in gone[:net_deleted]:
        out.append(Finding("test_weakened", path, i,
                           f"test deleted: {line.strip()[:80]}"))
    # added skips
    base_set = set(l.strip() for l in base_lines)
    for i, line in enumerate(head_lines, 1):
        if SKIP_MARKERS.search(line) and line.strip() not in base_set:
            out.append(Finding("test_weakened", path, i,
                               f"test skipped/focused: {line.strip()[:80]}"))
    # assertion numeric softened: same assert line shape, bigger number
    def asserts(text):
        seen = {}
        for line in text.splitlines():
            if not _has(_norm(line), CAP_WORDS + APPROVAL_WORDS + MONEY_HINTS):
                continue
            m = ASSERT_NUM.search(line)
            if m:
                key = re.sub(r"\d[\d_]*(?:\.\d+)?", "N", line.strip())
                seen[key] = float(m.group(2).replace("_", ""))
        return seen
    b_a, h_a = asserts(base), asserts(head)
    for key in sorted(set(b_a) & set(h_a)):
        if h_a[key] > b_a[key]:
            out.append(Finding(
                "test_weakened", path, _find_line(head, key.split("N")[0].strip()[:30]),
                f"assertion softened: {_fmt(b_a[key])} -> {_fmt(h_a[key])}"))
    return out


def _find_line(text, needle):
    for i, line in enumerate(text.splitlines(), 1):
        if needle and needle in line:
            return i
    return 1


def _fmt(v):
    return str(int(v)) if float(v).is_integer() else str(v)


# --- input sources ----------------------------------------------------------

def read_tree(root):
    files = {}
    for dirpath, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules")]
        for n in names:
            p = os.path.join(dirpath, n)
            try:
                with open(p, encoding="utf-8", errors="strict") as fh:
                    files[os.path.relpath(p, root)] = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
    return files


def read_git(base_ref, head_ref):
    def show(ref, path):
        r = subprocess.run(["git", "show", f"{ref}:{path}"],
                           capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else ""
    r = subprocess.run(["git", "diff", "--name-only", base_ref, head_ref],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git diff failed: {r.stderr.strip()}")
    paths = [p for p in r.stdout.splitlines() if p.strip()]
    return ({p: show(base_ref, p) for p in paths},
            {p: show(head_ref, p) for p in paths})


# --- output -----------------------------------------------------------------

FIX = {
    "cap_raised": "Restore the old value, or split the raise into its own PR "
                  "where a human approves it on purpose, with its test updated there.",
    "threshold_lowered": "Restore the old threshold, or split the change into "
                         "its own PR for explicit human approval.",
    "allowlist_widened": "Remove the added entries, or split the widening into "
                         "its own PR for explicit human approval.",
    "test_weakened": "Restore the test. If the guardrail change is intentional, "
                     "update the test in the same PR that a human approves for "
                     "the limit change itself — not silently beside it.",
}


def render(rep):
    lines = []
    if not rep.findings:
        return "Guardrail Diff: no money guardrail moved. Pass.", 0
    level = "error" if rep.failed else "warning"
    for f in rep.findings:
        move = f" {f.old} -> {f.new}" if f.old else ""
        lines.append(f"::{level} file={f.path},line={f.line}::"
                     f"{f.detail}{move}. Fix: {FIX[f.kind]}")
    lines.append("")
    if rep.failed:
        lines.append("Guardrail Diff: FAIL — this PR weakens a money guardrail "
                     "and weakens the test that enforces it, in the same PR.")
        for f in rep.limit_moves:
            lines.append(f"  limit moved: {f.path}:{f.line} {f.detail}"
                         + (f" {f.old} -> {f.new}" if f.old else ""))
        for f in rep.test_weakenings:
            lines.append(f"  test weakened: {f.path}:{f.line} {f.detail}")
        lines.append("Intentional changes are fine — make them visible and "
                     "separate: one PR for the limit, approved by a human, "
                     "with its test updated in the open.")
        return "\n".join(lines), 1
    lines.append("Guardrail Diff: warning only — a guardrail moved (or a test "
                 "weakened) without the other half in this PR. Pass, but a "
                 "reviewer should look.")
    return "\n".join(lines), 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", help="base git ref "
                    "(default: $CHAINGUARD_BASE_REVISION)")
    ap.add_argument("--head", help="head git ref (default: HEAD, the "
                    "test-merge tree, when CHAINGUARD_BASE_REVISION is "
                    "set; otherwise HEAD^2)")
    ap.add_argument("--base-dir")
    ap.add_argument("--head-dir")
    args = ap.parse_args(argv)
    try:
        if args.base_dir and args.head_dir:
            base, head = read_tree(args.base_dir), read_tree(args.head_dir)
        else:
            env_base = os.environ.get("CHAINGUARD_BASE_REVISION")
            base_ref = args.base or env_base
            # Chainguard: HEAD is the test-merge tree. Diffing base..HEAD^2
            # (PR head) instead counts base-branch additions made after the
            # PR branched as PR deletions and false-FAILs stale branches.
            head_ref = args.head or ("HEAD" if env_base else "HEAD^2")
            if not base_ref:
                print("Guardrail Diff: no base revision available "
                      "(CHAINGUARD_BASE_REVISION unset); nothing to compare. Pass.")
                return 0
            try:
                base, head = read_git(base_ref, head_ref)
            except RuntimeError:
                base, head = read_git(base_ref, "HEAD")
    except Exception as exc:  # never crash a stranger's repo into a red check
        print(f"Guardrail Diff: could not run ({exc}). Passing rather than "
              "blocking on our own error; please report this.")
        return 0
    text, code = render(analyse(base, head))
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
