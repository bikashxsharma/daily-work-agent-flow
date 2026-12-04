---
name: quick-implement
description: Implement a clear bounded change, validate it, and obtain an independent read-only review in one request.
---

# Quick implement

Read [shared workflow](../../references/workflow.md), [phase execution](../../references/execution.md), and [review protocol](../../references/review.md).

Use the text after `$quick-implement` as the task. No flags are needed. From an existing chat, hand off the full authorized task, relevant requirements, and approval evidence to `scripts/workflow.py quick-implement --exec` so the implementation runs with Sol/medium and workspace-write. If already inside that launcher worker, perform the work directly without another implementation worker. A read-only parent cannot grant write access to itself. Record the initial Git state so the later review can isolate this task from unrelated changes. For a clear small or medium change, inspect relevant code and instructions, implement the complete behavior, add meaningful regression coverage, and run focused validation. If requirements or safety decisions are materially unclear, return the decision to the chat before broad edits.

After implementation, launch one fresh read-only review through `scripts/workflow.py review --exec`. Pass the requested scope, current diff, requirements, relevant project guidance, and observed validation results. That review checks bugs, regressions, security, and project code practices together. Review uses Sol/medium by default. If the user explicitly asks for a high-model review, pass the internal `--high-model` option for Astra/high. The reviewer never edits. Fix in-scope blocking findings as the authorized writer, validate, and obtain one final focused review. Stop after that bounded cycle and report any remaining blockers; do not loop indefinitely or call a clean fix reviewed without checking it.

The implementation coordinator uses workspace-write and Sol/medium when launched through `workflow.py`. No automatic Git publication or deployment. Report the change, validation, review findings, and remaining limitations.
