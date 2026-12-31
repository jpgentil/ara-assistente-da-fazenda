---
name: principle-make-operations-idempotent
description: "Apply when handling inbound messages. The same external id must not create a second record."
---

# Make Operations Idempotent

Adapted from Lauren Tan's pstack `principle-make-operations-idempotent`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

A repeated `external_id` returns the stored reply and does not save again. Prove it with `python manage.py test herd.tests` or the live webhook tests.
