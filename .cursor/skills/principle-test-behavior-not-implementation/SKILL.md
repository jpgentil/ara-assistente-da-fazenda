---
name: principle-test-behavior-not-implementation
description: "Apply when writing or keeping a test. Assert what a caller can observe."
---

# Test Behavior, Not Implementation

Adapted from Lauren Tan's pstack `principle-test-behavior-not-implementation`. Source commit `6806285baa693aa11896f68bdb1b9d12d54ff779`.

A test should fail when the farmer-facing reply, the saved record, or the farm isolation breaks. It should keep passing when only a private helper changes.

Drive the assistant through `handle_inbound`, the webhook, or the simulator. Assert the reply and the database row. Do not assert private call order.
