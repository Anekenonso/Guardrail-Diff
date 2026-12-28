# Guardrail Diff — assumption/tradeoff log
Logged as each decision is made (Austin, 2026-12-28). Format: chosen / alternative / what breaks if wrong.

## A1. Language: Python 3 stdlib only
- Chosen: single Python script, zero dependencies, packages [git, python-3.13] in ci.yaml.
- Alternative: Node/TypeScript (Austin's shipped stack) or Go.
- Breaks if wrong: if Wolfi package name differs, check fails to start in VM — verify package name before submission; Python beginner level (Austin) means he reviews logic, not idiom.

## A2. Diff source: git diff $CHAINGUARD_BASE_REVISION..HEAD^2, fallback HEAD
- Chosen: per Chainguard docs, HEAD is test-merge commit, HEAD^2 is PR head, base env var given. Locally, --base/--head args + fixture dirs.
- Alternative: GitHub API PR diff.
- Breaks if wrong: API needs network/token — kills zero-egress claim. Git route is documented; fallback keeps local/unseen-repo runs working.

## A3. Detection is pattern-based on diff lines, not AST
- Chosen: regex over added/removed lines with money-keyword context.
- Alternative: per-language AST parsing.
- Breaks if wrong: clever encodings missed (stated as honest limit); AST empire would blow scope/reuse. False positives are the real kill risk — mitigated by verdict matrix A4.

## A4. Verdict matrix: raise alone = warning, raise + test weakened same PR = fail
- Chosen: two-tier. Allowlist widen alone = warning; + test weakened = fail. Test weakening alone = warning.
- Alternative: fail on any raise.
- Breaks if wrong: failing intentional raises makes teams delete the check (reuse death). Warning-only would make it a comment bot, not a verdict.

## A5. Money-keyword gating
- Chosen: numeric change only counts if identifier/key contains cap|limit|max|threshold|allowance|budget|spend|refund|payout|approval (case-insensitive) or file is money-config named.
- Alternative: any numeric constant increase.
- Breaks if wrong: too narrow misses renamed caps; too broad false-positives on timeouts/ports — unseen-repo test sinks it.

## A6. Approval threshold direction: lowering = weakening
- Chosen: identifiers with approval|threshold|review|signoff: decrease counts as weakening (less money needs human approval). Cap/limit: increase = weakening.
- Alternative: treat all increases alike.
- Breaks if wrong: inverted semantics flag safe changes / miss dangerous ones. Documented in README spec table.

## A7. Test weakening definition
- Chosen: test file (path contains test/spec/__tests__) with deleted test case, added skip/xfail/only, or assertion numeric raised to match/exceed new cap, or equality assertion replaced by range/truthy.
- Alternative: any test deletion anywhere.
- Breaks if wrong: unrelated test cleanup + legit cap raise = false fail. Correlation requires same PR; keyword overlap with limit name strengthens, not required in v1.

## A8. Repo is private; build locally, push branch+PR via connector
- Chosen: verify access (done: private, README+LICENSE), build in workspace/builds/guardrail-diff, push one branch, Austin merges, visibility untouched.
- Alternative: ask Austin to make public first.
- Breaks if wrong: submission needs public repo eventually — Austin flips before submit; building now loses nothing.

## A9. Fixtures as base/head directory pairs, not real git history
- Chosen: fixtures/<case>/base + head trees; runner diffs trees. Planted + clean + raise-alone + allowlist cases.
- Alternative: scripted git repos per fixture.
- Breaks if wrong: tree diff ≠ git diff edge cases (renames) untested in v1; git path tested separately on this repo itself.

> Internal working logs. Remove docs/internal/ before making this repo public for submission.
