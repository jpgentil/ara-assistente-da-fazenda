---
name: no-comments
description: "Strip comments and explanatory docstrings, then run the repository comment check. Use when a change adds comments or when asked to clean comments."
---

# No comments

Adapted from Lauren Tan's pstack `no-comments`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

This repository allows only a shebang and an encoding line. Explanatory docstrings count as comments. `scripts/check_no_comments.py` is the gate.

## Steps

1. Read the current diff, or the files the caller named.
2. Delete every comment and explanatory docstring outside the allowlist.
3. If a comment claimed a constraint, encode that constraint in a type, test, or check, then delete the comment.
4. Run `python scripts/check_no_comments.py`.
5. Run `./scripts/check.sh` before finishing.
6. Report what was deleted and any constraint that still needs a check.
