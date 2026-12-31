---
name: tdd
description: "Use when fixing a bug that has a cheap local test. Write the failing test first, then the smallest fix."
---

# TDD

Adapted from Lauren Tan's pstack `tdd`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

1. Name the intended behavior and the smallest reproduction.
2. Add the smallest test that fails for that reason. Prefer `python manage.py test` on the matching module.
3. Run that test and confirm it fails before the fix.
4. Make the smallest production change.
5. Rerun the test, then `./scripts/check.sh`.

Do not weaken an existing assertion to match a wrong implementation. If a failing test is impractical, use the closest executable check and say why.
