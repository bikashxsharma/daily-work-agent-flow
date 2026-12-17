# V2 audit and implementation decisions

Audit date: 2026-12-17. Starting branch: `master`, clean. Development branch:
`feature/daily-agent-workflow-v2`. Installed CLI: `codex-cli 0.160.1`.
No repository AGENTS.md was found. All four skills, four agents, six profiles,
eight Python scripts, references and documentation were inspected.

## Preserve

The existing model profiles, explicit stronger-model opt-in, independent read-only
processes, argv-based subprocess construction, connector opt-in, owned symlink
installation and artifact safeguards remain useful. All 19 baseline behavior tests
passed before implementation. Legacy entry points remain available.

## Improve

V1 delegates orchestration to prose. It has no durable task queue, approval binding,
worktree allocator, memory retrieval, publication adapter or enforced correction
counter. Noninteractive workers are ephemeral and temporary worker homes do not
establish native memory persistence. V2 adds deterministic state and gates around
fresh Codex phase workers. It does not replace the artifact helper or old launcher.

V1 validation assumed exactly four skills and required global installation even for
source checks. V2 separates source checks from installed-link validation and preserves
user-owned review variants. Installer changes add the terminal entry point, rollback
of newly created links on failure, and explicit restoration of archived review skills.
RPC timeouts now use an overall deadline rather than restarting on each notification.

## Architecture

```mermaid
flowchart TD
  A[Codex skills / work CLI] --> B[Shared Python engine]
  B --> C[Private SQLite tasks and memory]
  B --> D[Isolated Git worktree]
  D --> E[Read-only planner]
  E --> F{Risk / scope approval}
  F --> G[Workspace-write implementer]
  G --> H[Configured validation]
  H --> I[Independent read-only reviewer]
  I -->|bounded corrections| G
  I --> J[Ready for MR]
  J -->|trusted opt-in| K[Draft provider adapter]
```

A small standard-library implementation avoids a required server, Docker, vector
store or cloud memory provider. Independent tasks get independent worktrees and
locks; waiting for human approval does not retain a running worker. Execution is
foreground unless the user runs it under their own terminal/process manager.

## Migration and trade-offs

New skills are additional managed links; `$implement` and `$quick-implement` keep
their legacy behavior. Model names are inherited from existing profiles, not guessed
from newest documentation. No global installation or memory indexing is performed
while developing this change.

Persistent worker homes are repository scoped. This costs some storage but avoids
mixing unrelated project history. Native memories are opt-in, because this machine
reports the feature available but disabled. Structured task memory works independently.
Optional CASS search requires a separately installed compatible binary and explicit
configuration. External memory tools were evaluated, not installed.

The engine fails closed on malformed worker reports and incomplete gates. This adds
one review turn even for a quick fix, as required. Memory budgets are approximate
retrieval limits, not measured tokenizer counts. No token savings are claimed.

## Implementation sequence

1. Audit and verify CLI/docs.
2. Implement state, routing, worktrees, approvals and worker contracts.
3. Add memory retrieval/capture and optional historical search.
4. Add daily skills, CLI, safe installer and migration documentation.
5. Test isolated scenarios, review independently, correct and reverify.

No blocking architectural choice was discovered. Repository-specific base branches,
validation commands, resource setup and publication policy must come from trusted
configuration; the workflow must report missing configuration instead of inventing it.
