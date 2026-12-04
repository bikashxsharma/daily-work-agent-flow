# Phase execution

Run read-only planning and reviewing through a fresh process unless already inside the launcher's verified read-only worker:

```sh
python3.11 /absolute/central/scripts/workflow.py plan --repo /absolute/application --exec 'Task and relevant plan input'
python3.11 /absolute/central/scripts/workflow.py review --repo /absolute/application --exec 'Scoped change and requirements'
```

The launcher pins `read-only` and `approval_policy="never"`, disables subagents in those workers, and excludes external MCP/apps by default. It uses an isolated Codex home. Native agent defaults may be overridden by a writable parent, so a writable subagent alone does not enforce read-only review.

For a current, explicit high-model plan or review request, add the internal `--high-model` launcher option. Ordinary planning and review use Sol/medium; the high-model version uses Astra/high. The skill selects this option from the user's plain-language request. A request to avoid a high model stays on Sol.

`$quick-implement` uses one writable implementer followed by a fresh read-only reviewer. If a blocking finding is fixed, validate the fix and obtain one final focused review. Report remaining blockers after that cycle. `$implement` stops after implementation and validation unless the user separately asks for review.

The launcher separates parsed controls from JSON-encoded task text. Task text cannot grant itself write access or select a high model. A headless `--exec` writable worker may report a missing decision to its caller; it cannot invent approval.
