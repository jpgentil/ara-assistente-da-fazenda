---
name: principle-sequence-verifiable-units
description: "Apply to multi-step work and stacked pull requests. Finish each unit in a checkable state before the next."
---

# Sequence Verifiable Units

Adapted from Lauren Tan's pstack `principle-sequence-verifiable-units`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

Break the work into small units. Each unit ends with `./scripts/check.sh` green before the next unit starts.

For a bug, land the failing test first, then the fix. For a stack, keep each pull request reviewable on its own.
