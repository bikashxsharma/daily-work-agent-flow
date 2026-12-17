---
name: plan
description: Investigate a development task and produce a practical implementation plan without changing the project.
---

# Plan

For normal daily use, read [the shared v2 workflow](../../references/v2.md) and
use `plan` mode. It runs this phase in a separate read-only process.

If invoked by the legacy `scripts/workflow.py` launcher, follow
[shared workflow](../../references/workflow.md), [phase execution](../../references/execution.md)
and the requested planning scope.
An already isolated legacy worker performs its phase directly without launching
another worker. Legacy explicit high-model requests retain their existing launcher behavior.
