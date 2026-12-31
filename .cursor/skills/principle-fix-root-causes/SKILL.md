---
name: principle-fix-root-causes
description: "Apply when debugging. Fix the first place the system went wrong, not the symptom."
---

# Fix Root Causes

Adapted from Lauren Tan's pstack `principle-fix-root-causes`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

Reproduce first. Trace the wrong reply or the wrong saved row back to the decision that caused it. A guard is a fix only when the bad state is legitimate.
