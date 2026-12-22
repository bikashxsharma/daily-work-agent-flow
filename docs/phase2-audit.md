# Phase 2 audit and architecture

Audited the existing engine, SQLite tasks, phase worker launcher, memory, worktree
operations, approval/recovery paths, publication adapters, CLI, global skills,
installer/validator and behavioral tests before extending them. Starting checkout
was clean on `feature/daily-agent-workflow-v2`. Work proceeds on
`feature/local-dashboard-queue` without rewriting the foundation.

The foundation had no background scheduler, global execution cap, events, command
queue or HTTP UI. It did have reusable task IDs, worktree paths, plan/snapshot approval,
bounded correction loops, private memory, safe Git arguments and isolated Codex roles.
The 19 legacy setup tests remain passing. No repository AGENTS.md was found.

## Integration

```mermaid
flowchart LR
  C[CLI / Codex skills] --> Q[Markdown intake]
  C --> E[Existing Engine]
  Q --> DB[(Existing tasks.sqlite3)]
  S[Detached scheduler] --> DB
  S --> W[Detached task worker processes]
  W --> E
  E --> L[Global leases and resource reservations]
  E --> P[Independent Codex phase processes]
  E --> DB
  H[Authenticated loopback HTTP UI] --> DB
  H --> S
```

Only additive tables are added to the existing database: queue records/items, jobs,
execution runs, controls, events and service settings. Memory remains in the existing
memory store. The UI and scheduler are separate processes so closing the dashboard
cannot stop active work. Process-held file locks back SQLite run records; inherited
locks continue counting orphaned model children. Background workers reuse Engine,
including validation, review/corrections, memory capture and provider authorization.

Python stdlib HTTP and vanilla browser assets keep installation dependency-free.
Three-second authenticated polling provides live state without model calls. All
rendered task content uses text nodes; API data is allowlisted and sanitized. HTTP
access logs are disabled, and private auth tokens are carried in URL fragments then
browser session storage, never request query strings.

Queue parsing uses normal Markdown checkboxes and optional metadata. Registration
is durable and idempotent. Explicit revision resolution avoids silently rewriting
running work. Dependency admission checks actual Git ancestry, not an MR status
assumption. Worktree creation interruptions block rather than creating duplicate work.
Configured resources and explicit source paths in plans constrain likely conflicts;
semantic conflict freedom is not promised.

## Deliberate boundaries

- Foreground v2 Engine tasks participate in the same execution cap; legacy raw
  launcher compatibility sessions do not. Managed concurrency uses the new entry points.
- Phase selection narrows and replans before approval; arbitrary prose phase execution
  is not asserted to be mechanically verified.
- Dependencies wait for changes in the selected local base. No automatic fetch,
  merge, stacking or deployment is introduced.
- No launchd/system service is installed. Detached processes survive editor closure;
  users start the service after reboot to recover persisted state.
- Browser/OS notifications and inference metrics are reported only when available.
- All automated provider/model behaviors are simulated; no real external MRs are
  created by automated tests.
