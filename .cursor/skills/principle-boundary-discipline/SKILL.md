---
name: principle-boundary-discipline
description: "Apply when handling webhooks, settings, or external APIs. Validate at the boundary and keep business logic inside."
---

# Boundary Discipline

Adapted from Lauren Tan's pstack `principle-boundary-discipline`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

Validate tokens, JSON, and provider URLs where the request or environment enters. After that, the assistant works with parsed values. Secrets stay in environment variables.
