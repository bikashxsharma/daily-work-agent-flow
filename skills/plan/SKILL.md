---
name: plan
description: Investigate a development task and produce a practical implementation plan without changing the project.
---

# Plan

Read [shared workflow](../../references/workflow.md) and [phase execution](../../references/execution.md).

Use the task text after `$plan` as the request. No flags are needed. Read applicable repository instructions, relevant documentation, current code, and tests. Clarify material product or data decisions; make routine engineering decisions yourself. For a small clear task, keep the plan short.

Return a reviewable plan with scope, current behavior, proposed changes, affected files or modules, important contracts and migrations, validation commands, risks, and open decisions. Mark it proposed and stop before application edits. Do not treat a file named `plan.md` as approval.

Run the planning work in a fresh read-only session through `scripts/workflow.py plan --exec` unless this is already that verified worker. The default launcher selects Sol/medium. If the current request explicitly asks for a high model or Astra, pass the internal `--high-model` option for Astra/high; the user need not type a flag. A skill mention in an existing chat cannot change that chat's model or permissions. Save a plan only when the user explicitly asks for a file and a writable coordinator can do so without giving the planner write access.
