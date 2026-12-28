# Guardrail Diff — detection spec (Phase 0, locked 28 Dec 2026)

## Chainguard Checks format (verified from primary docs, 28 Dec 2026)
- Config: `.chainguard/ci.yaml`, `version: 1`, `environment.packages`, `checks.<name>.cmd|script|steps`.
  Source: https://www.chainguard.dev/docs/chainguard/checks/configuration
- Runtime: fresh microVM per check, BusyBox+tar base; every tool incl. `git` must be declared in packages.
- Network: none unless `network.egress` lists hosts. Guardrail Diff declares none.
- Diff inputs: repo history is in the VM; `CHAINGUARD_BASE_REVISION` = base commit (HEAD^1),
  `HEAD` = test-merge commit, `HEAD^2` = PR head. Documented: `git diff "$CHAINGUARD_BASE_REVISION" HEAD`.
  The script diffs base..`HEAD` (test-merge tree), never base..`HEAD^2`: a two-dot diff against
  the PR head counts base-branch additions made after the PR branched as PR deletions and
  false-FAILs stale branches (advanced-base regression test covers this).
- Output contract: exit code decides pass/fail; `::error file=,line=::` / `::warning` lines become
  PR annotations (max 50, last 1 MiB of log); annotations alone never change pass/fail.
- Config is read from the PR itself — a PR can change the checks that judge it (the clause this builds from).
- Single-file layout: non-YAML files directly in `.chainguard/` invalidate config, so the script
  lives at repo root (`guardrail_diff.py`), copied alongside `.chainguard/ci.yaml`.
- Catalogue: best Checks copied into an unseen repo; must pass on nothing, zero egress, explain
  failures well enough for an agent to fix.

## Detection spec
- Limit moves: numeric assignment (code/config/env) whose identifier carries a money keyword.
  Cap-class rises = weakening; approval-class falls = weakening; allowlist entry additions = widening.
- Test weakening: deleted test case, added skip/xfail/.only, assertion numeric softened upward.
- Verdict: limit move AND test weakening in same PR = fail (exit 1). Either alone = warning (exit 0).
  Nothing = silent pass. Internal error = pass with message (never block a stranger's repo on our bug).
- Every finding: file:line, old → new, exact fix text an agent can act on.

## Refusals
No LLM in verdict. No network. No required config. No AST empire. No invented victims/users.
