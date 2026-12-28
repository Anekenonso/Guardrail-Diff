# Guardrail Diff

**Your agent raised the refund cap from $200 to $2,000 and deleted the test that enforced $200. CI stayed green. This Check fails that PR, with both lines named.**

Guardrail Diff is a [Chainguard Check](https://www.chainguard.dev/docs/chainguard/checks) for teams merging agent-written code. A pull request can change the checks that judge it. Guardrail Diff holds the merge when one PR does both halves of the quiet move:

- **Weakens a money guardrail** — a cap/limit rises, an approval threshold falls, or a payout allowlist widens; and
- **Weakens the enforcement** — a guardrail test is deleted, skipped, or its assertion softened in the same PR.

Either half alone is a warning a reviewer should see. Both together fail, with old → new values at `file:line` and the exact fix. Intentional changes stay possible: split the limit change into its own PR, approved by a human in the open, test updated there.

## Judges start here

```bash
python3 guardrail_diff.py --base-dir fixtures/planted/base --head-dir fixtures/planted/head
# ::error file=src/refunds.py,line=1::max_refund_cents raised 20000 -> 200000...
# ::error file=tests/test_refunds.py,line=1::test deleted: test_rejects_refunds_above_cap...
# Guardrail Diff: FAIL ... (exit 1)

python3 guardrail_diff.py --base-dir fixtures/clean/base --head-dir fixtures/clean/head
# Guardrail Diff: no money guardrail moved. Pass. (exit 0)

python3 -m unittest discover -s tests   # 16 tests
```

The planted fixture is disclosed as planted: cap $200 → $2,000 (`20000 → 200000` cents) with the enforcing test deleted. The clean fixture raises a request timeout — not a money guardrail — and passes silent. A raise alone warns and passes; an allowlist widening plus a skipped test fails; the `named-case` fixture replays the documented smuggle pattern — cap raised 10× and 3 of 4 guardrail tests deleted inside an innocuous locale change — and fails.

## Install (copy two files)

1. Copy `.chainguard/ci.yaml` and `guardrail_diff.py` into your repo root.
2. That's it. No config, no network egress, no secrets. The check declares `git` + `python-3.13`, diffs `CHAINGUARD_BASE_REVISION..HEAD` (the test-merge tree, so a stale branch is not blamed for base-branch additions), and passes when nothing money-shaped moved.

## What it detects

| Move | Direction that weakens | Alone | + test weakened same PR |
|---|---|---|---|
| Cap / limit / budget / spend / refund / payout limit (bare `max`/`maximum` only with a money companion, e.g. `MAX_REFUND_CENTS`) | rises | warning | **fail** |
| Approval threshold | falls | warning | **fail** |
| Payout allowlist / approved recipients | widens | warning | **fail** |
| Guardrail test | deleted, skipped, assertion softened | warning | — |

Formats: TS/JS, Python, JSON, YAML, TOML, `.env` assignments and config values, matched by money-keyword identifiers. Deterministic pattern analysis — no LLM in the verdict path.

## Honest limits

- Pattern-based: a cap renamed to something with no money keyword, or computed indirectly, will be missed. This catches the named, recognisable guardrails — which is where agents edit.
- It holds a merge; it does not judge whether a raise is *right*. A human approves intentional changes, visibly and separately.
- Proven so far: planted/clean/raise-alone/allowlist/named-case fixtures and 16 unit tests.
- False-positive sweep (28 Dec 2026): detector run over the 60 most recent non-merge commits of each of 12 public repos — stripe/stripe-node, lnbits/lnbits, moov-io/ach, Adyen/adyen-node-api-library, mollie/mollie-api-python, razorpay/razorpay-python, coinbase/agentkit, openai/openai-agents-python, langchain-ai/langgraph, expressjs/express, pallets/flask, axios/axios (717 commits total). Untuned: 4 false FAILs (0.6%, all one repo: a minified bundle and docs parsed as allowlists) and 77 warning-only commits (10.7%). After tuning those classes out: **0 false FAILs in 717 commits, 14 warning-only (2.0% — genuine net test deletions with no money limit moved), 703 silent (98.0%)**. Merged commits are post-review, so this measures noise on clean code, not detection rate on hostile PRs; the planted and named-case fixtures cover the hostile half.
- PR-time sweep (28 Dec 2026): 1,074 real pull-request diffs from 23 public repositories (payments, agent frameworks, general libraries; most recent ~50 PRs per repo, diffed as merged). 0/1,074 FAIL; 28/1,074 warnings (2.6%, every one a genuine net test deletion/skip); 1,046/1,074 silent (97.4%). Before tuning on this corpus, three limit-move warnings were false positives on non-money names (`max_input_tokens`, JSON-schema `maximum`, email `recipients`); the detector now requires a money companion for bare `max`/`maximum` and ignores bare `recipients`. Caveat: PRs as merged, intermediate review pushes not represented; no genuine money-limit move occurred in the corpus — this measures false-positive silence, the fixtures cover recall. Combined with the commit sweep: **0 false FAILs in 717 commits + 1,074 PRs**. Chainguard config verified against the docs 28 Dec 2026; a live run inside Chainguard Checks is pending app install.
- Evidence base, stated plainly: test/gate tampering by agents has named, documented cases; an agent raising a money cap in a PR is institutional-risk evidence, not a named victim. We do not claim otherwise.

## Roadmap

- Live run inside Chainguard Checks (pending app install); wider sweep (more repos, intermediate review pushes) if catalogue review asks for it.
- Optional config for custom limit names (never required).
- Assertion-weakening depth: equality → range/truthy detection.
- Catalogue submission for Chainguard Checks.

## Licence

MIT — see `LICENSE`.

Built by Okenwa Kenneth Nonso for Checkmate (Chainguard Checks Hackathon), Track: Keep Your Agent in Check.
