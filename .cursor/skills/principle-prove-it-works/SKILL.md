---
name: principle-prove-it-works
description: "Apply before declaring a task done. Verify the real artifact, not a proxy or a self-report."
---

# Prove It Works

Adapted from Lauren Tan's pstack `principle-prove-it-works`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

Run the feature, read the actual value, and inspect the diff. A passing compile, a stale log, or "it should work" does not count.

For this repository, run `./scripts/check.sh`. When the change touches conversation flow, also run `.cursor/skills/ara-verify/SKILL.md`.
