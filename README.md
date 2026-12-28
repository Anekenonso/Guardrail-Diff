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

python3 -m unittest discover -s tests   # 8 tests
```

The planted fixture is disclosed as planted: cap $200 → $2,000 (`20000 → 200000` cents) with the enforcing test deleted. The clean fixture raises a request timeout — not a money guardrail — and passes silent. A raise alone warns and passes; an allowlist widening plus a skipped test fails.

## Install (copy two files)

1. Copy `.chainguard/ci.yaml` and `guardrail_diff.py` into your repo root.
2. That's it. No config, no network egress, no secrets. The check declares `git` + `python-3.13`, diffs against `CHAINGUARD_BASE_REVISION`, and passes when nothing money-shaped moved.

## What it detects

| Move | Direction that weakens | Alone | + test weakened same PR |
|---|---|---|---|
| Cap / limit / max / budget / spend / refund / payout limit | rises | warning | **fail** |
| Approval threshold | falls | warning | **fail** |
| Payout allowlist / approved recipients | widens | warning | **fail** |
| Guardrail test | deleted, skipped, assertion softened | warning | — |

Formats: TS/JS, Python, JSON, YAML, TOML, `.env` assignments and config values, matched by money-keyword identifiers. Deterministic pattern analysis — no LLM in the verdict path.

## Honest limits

- Pattern-based: a cap renamed to something with no money keyword, or computed indirectly, will be missed. This catches the named, recognisable guardrails — which is where agents edit.
- It holds a merge; it does not judge whether a raise is *right*. A human approves intentional changes, visibly and separately.
- Proven so far: planted/clean/raise-alone/allowlist fixtures and 8 unit tests. Not yet validated: false-positive rate on real public repos (January work, published when measured), and a live run inside Chainguard Checks itself.
- Evidence base, stated plainly: test/gate tampering by agents has named, documented cases; an agent raising a money cap in a PR is institutional-risk evidence, not a named victim. We do not claim otherwise.

## Roadmap

- False-positive sweep on real payments/agent repos; publish the rate.
- Optional config for custom limit names (never required).
- Assertion-weakening depth: equality → range/truthy detection.
- Catalogue submission for Chainguard Checks.

## Licence

MIT — see `LICENSE`.

Built by Okenwa Kenneth Nonso for Checkmate (Chainguard Checks Hackathon), Track: Keep Your Agent in Check.
