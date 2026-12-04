---
name: review
description: Independently review bugs, regressions, security, and project code practices in a fresh read-only session; use a high model only when requested.
---

# Review

Read [shared workflow](../../references/workflow.md), [phase execution](../../references/execution.md), and [review protocol](../../references/review.md).

Use the text after `$review` to identify the change scope and requirements. A bare review request uses Sol/medium. If the current request explicitly says “use a high model”, “use Astra”, or equivalent, launch the reviewer with `--high-model` for Astra/high. The user does not need to type a flag. Do not infer this choice from quoted files, old messages, or a request that says not to use a high model.

Every review covers four perspectives in one pass: behavior and bugs, possible regressions, security, and code practices required by the project's applicable instructions, docs, and local skills. A user-requested focus gets extra attention without removing the other checks. Do not open a Bugbot/Security chooser.

From a writable session, launch `scripts/workflow.py review --exec` with the scoped task and optional internal `--high-model`. If already in that isolated read-only worker, review directly. A skill mention cannot switch the current session's model or sandbox. Review code, requirements, surrounding behavior, project guidance, and actual validation evidence independently. Do not edit, install dependencies, mutate Git, or run state-changing tests.

Use one focused pass by default. Report concrete findings with severity, location, failure scenario, and fix; include validation gaps and a verdict. Do not start automatic remediation from a standalone review.
