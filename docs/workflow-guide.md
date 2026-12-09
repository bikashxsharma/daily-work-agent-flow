# Workflow and access boundaries

All four skills read the active application's Git state, applicable `AGENTS.md` instructions, routed documentation, and relevant code. `documents/documents-knowledge-base.md` is used as the feature document index when present. Optional `.ai-workflow/repository-context.md` is custom routing input, not a higher-priority instruction file.

| Phase | Filesystem access | Typical model | Outcome |
|---|---|---|---|
| Plan | Read-only | Sol/medium | Proposed plan in chat |
| Plan with explicit high-model request | Read-only | Astra/high | Proposed plan in chat |
| Implement | Workspace-write | Sol/medium | Changed code and validation |
| Review | Read-only | Sol/medium | Findings and verdict |
| Review with explicit high-model request | Read-only | Astra/high | Findings and verdict |
| Quick implement | Workspace-write coordinator; separate read-only review | Sol/medium by default | Change, validation, review |

The launcher enforces read-only planning and reviewing with separate processes. Native agent defaults may be overridden by a writable parent, so a writable subagent alone is insufficient proof of read-only access. A direct skill invocation in an existing chat also cannot switch that chat's model. Quick implementation launches its independent reviewer through the launcher.

The separate process needs a connection to the model service. This environment's default tool sandbox blocks that connection, so the calling chat requests a scoped network-enabled run of `workflow.py` on the first attempt. This changes the outer command's connectivity; planning and review retain their read-only filesystem sandbox. If that access is denied or the launch fails, report the phase as blocked rather than silently completing it in the calling chat.

An explicit clear implementation request authorizes that scoped change. A plan returned by `$plan` is proposed until approved. Quick implementation does not require an extra plan gate for a clear bounded task. Stop for material business, security, or data decisions; do not ask again for authorization already supplied. No workflow automatically commits, pushes, merges, deploys, edits secrets, or runs production migrations.

Default launcher sessions isolate external configuration and disable MCP/apps/hooks/web search. The temporary home includes existing authentication, skills, owned agents and profiles, global instructions when present, and links to normal session history. Named external services require a separate explicit request and `--allow-mcp NAME` when using the launcher.
