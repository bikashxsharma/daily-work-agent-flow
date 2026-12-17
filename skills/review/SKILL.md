---
name: review
description: Independently review bugs, regressions, security, and project code practices in a fresh read-only session; use a high model only when requested.
---

# Review

For normal daily use, read [the shared v2 workflow](../../references/v2.md) and
use `review` mode. It runs this phase in a separate read-only process.

If invoked by the legacy `scripts/workflow.py` launcher, follow
[shared workflow](../../references/workflow.md), [phase execution](../../references/execution.md)
and [review protocol](../../references/review.md).
An already isolated legacy worker performs its phase directly without launching
another worker. Legacy explicit high-model requests retain their existing launcher behavior.
