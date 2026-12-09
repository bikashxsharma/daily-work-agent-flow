---
name: implement
description: Implement an approved plan or a clear authorized development change, with focused validation.
---

# Implement

Read [shared workflow](../../references/workflow.md) and [phase execution](../../references/execution.md). Use the text after `$implement` as the task; no flags are needed.

Verify the requested scope and any needed plan approval. An explicit clear implementation request is authorization. Read current code, relevant docs and repository instructions before editing. Make the smallest complete change, including meaningful tests and existing feature documentation when behavior changes. Run risk-appropriate validation and inspect the final diff and Git status.

Work in workspace-write. Do not stage, commit, push, merge, deploy, edit secrets, or run production migrations automatically. Preserve unrelated changes. Report changed behavior, files, validation results, and remaining limitations. Implementation alone does not start an independent review; use `$quick-implement` when the user wants implementation and review in one request.

From an existing chat, hand off the full authorized task, relevant plan or requirements, and approval evidence to `scripts/workflow.py implement --exec` so the implementation runs with Sol/medium and workspace-write. If already inside that launcher worker, implement directly; do not launch another worker. A read-only parent cannot grant write access to itself or bypass its boundary. Report the worker's actual changes and validation to the user.
