# Guardrail Diff — design decisions not in Austin's prompt
Running list with options considered (Austin, 2026-12-28). Picks page at end of build phase.

## D1. Check name in ci.yaml: `guardrail-diff`
- Options: guardrail-diff / money-guardrails / keep-agent-in-check. Chosen first: matches repo/product name, judge-searchable.

## D2. Failure output voice: plain, agent-fixable, no scolding
- Options: terse lint style / narrative explanation / structured blocks. Chosen: structured block per finding — what moved, old→new, file:line, exact fix options. TASTE plain-language rule.

## D3. Warning vs fail visual: ::warning vs ::error annotations
- Options: fail-only output / two-tier annotations. Chosen two-tier mirroring verdict matrix; annotations don't affect pass, exit code does.

## D4. Layout: .chainguard/ci.yaml single-file + guardrail_diff.py at repo root of check folder
- Options: ci/ directory layout / single file. Chosen single-file: copy-one-folder reuse story, smallest unseen-repo surface. Note: non-yaml files directly in .chainguard/ invalidate single-file layout per docs — script must live OUTSIDE .chainguard/ (repo root or checks/ folder). Copy story = .chainguard/ci.yaml + guardrail_diff.py.

## D5. README lead: headline finding first, proof table second
- Options: feature list / problem-first. Chosen problem-first per TASTE; planted PR numbers up front.

## D6. No logo/branding yet
- Options: design mark now / defer. Chosen defer: Austin approves branding before implementation; prototype phase needs no mark. Concepts later if wanted.
