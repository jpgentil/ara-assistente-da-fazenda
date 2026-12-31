---
name: correct
description: "Turn a repeated agent mistake into a mechanism. Prefer architecture, then a check whose error says how to fix it, then a test. Update the AGENTS.md rule table last."
---

# Correct

Adapted from Lauren Tan's pstack `correct`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

When the same mistake happens twice, change the repository so the next agent cannot repeat it.

## Order

1. Remove the wrong path in the code.
2. Add a lint, CI check, or runtime guard whose error names the fix.
3. Add a test of the observable behavior.
4. Update the rule table in `AGENTS.md` last.

Prove the new check fails on the old mistake. Run `./scripts/check.sh`. The local command and CI must stay the same.
