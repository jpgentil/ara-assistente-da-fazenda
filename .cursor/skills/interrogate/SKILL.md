---
name: interrogate
description: "Adversarial review of a change. Keep only findings proven by a run. Do not apply fixes."
---

# Interrogate

Adapted from Lauren Tan's pstack `interrogate`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

Try to break the change. A finding survives only when a command proves it.

## Scope

Use the caller's files. Otherwise use the branch diff against the base branch, including the working tree.

## Steps

1. Restate the intent from the request, the commits, and the pull request.
2. Try to break Phase 1 behavior: farm isolation, save only after `sim`, correction after `não`, invented values, duplicate messages, and secrets in code.
3. Prove each finding with `python manage.py test`, a focused repro, or `./scripts/check.sh`.
4. Drop anything that was not run.

## Output

- Intent
- Verified findings, each with the command and the output
- Dropped findings and why
