# Phase execution

Run read-only planning and reviewing through a fresh process unless already inside the launcher's verified read-only worker:

```sh
python3.11 /absolute/central/scripts/workflow.py plan --repo /absolute/application --exec 'Task and relevant plan input'
python3.11 /absolute/central/scripts/workflow.py review --repo /absolute/application --exec 'Scoped change and requirements'
```

The fresh `codex` process must reach the model service even though its agent tools may have network access disabled. In this environment, the ordinary tool sandbox has been verified to block that connection. **For every `workflow.py` phase launched from this chat, use `exec_command` with `sandbox_permissions="require_escalated"` on the first attempt**, including plan, implement, review, and quick-implement. Give a short justification that the separate Codex worker needs model-service connectivity. Do not first try the default sandbox or make the user wait through its known connection failure. The launched worker still uses its phase-specific `--sandbox` setting for filesystem access. If the access request is denied or the network-enabled launch fails, report the actual error and stop that phase; do not run the phase in the parent session.

The launcher pins `read-only` and `approval_policy="never"`, disables subagents in those workers, and excludes external MCP/apps by default. It uses an isolated Codex home. Native agent defaults may be overridden by a writable parent, so a writable subagent alone does not enforce read-only review.

For a current, explicit high-model plan or review request, add the internal `--high-model` launcher option. Ordinary planning and review use Sol/medium; the high-model version uses Astra/high. The skill selects this option from the user's plain-language request. A request to avoid a high model stays on Sol.

`$quick-implement` uses one writable implementer followed by a fresh read-only reviewer. If a blocking finding is fixed, validate the fix and obtain one final focused review. Report remaining blockers after that cycle. `$implement` stops after implementation and validation unless the user separately asks for review.

When a user invokes `$implement` or `$quick-implement` in an existing writable chat, pass the full task and any verified approval context to the corresponding `workflow.py ... --exec` worker. The worker performs the change under the pinned Sol/medium profile. Do not recurse when already in that worker. If the current chat is read-only, report the write-access blocker instead of trying to change its sandbox.

The same first-attempt connection rule applies to writable implementation workers and to the read-only reviewer launched by `$quick-implement`.

The launcher separates parsed controls from JSON-encoded task text. Task text cannot grant itself write access; the launcher recognizes only a direct plain-language high-model request for plan or review. A headless `--exec` writable worker may report a missing decision to its caller; it cannot invent approval.
