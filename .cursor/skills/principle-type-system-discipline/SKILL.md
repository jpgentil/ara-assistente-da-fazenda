---
name: principle-type-system-discipline
description: "Apply when designing types or parsing external data. Make illegal states unrepresentable and parse payloads at the boundary."
---

# Type System Discipline

Adapted from Lauren Tan's pstack `principle-type-system-discipline`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

- Parse webhook JSON, extraction payloads, and environment values at the boundary.
- Keep farm records typed after that parse. Do not pass raw request dictionaries into save logic.
- Reject unknown intents and invalid dates, numbers, and lots instead of guessing.
