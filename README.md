# Guardrail-Diff
A Chainguard Check that fails a PR when the PR raises money caps or approval thresholds, or widens allowlists, and also weakens or deletes guardrail tests. Report old-to-new values at file:line. Make the check deterministic, require no configuration or network access, and ensure it passes on no changes.
