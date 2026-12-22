# Phase 2 verification and delivery

## Observed results

- Combined suite: 103 tests passed in 116.722 seconds outside the outer sandbox.
- Final queue suite: all 24 passed, including three regressions added after combined
  test discovery (dependency changes, reverted source and unrefreshed source).
- Legacy installer/launcher/artifact suite: all 19 passed.
- In total, 125 distinct tests passed across the combined and targeted runs.
- Python compilation, JavaScript syntax, source/link validation and Git whitespace
  checks passed. Global installation validation passed after adding both new skills.
- Seven-task integration passed with real Git, SQLite, validation commands, queue
  scheduling, approvals, corrections, blocked work, dependency ancestry, process-state
  recovery and authenticated dashboard HTTP. Model/provider responses were simulated.
- Real process tests verify detached service startup/shutdown, one global three-slot
  cap and continuation independent of dashboard shutdown. Tests create no external MRs.

## Live Codex smoke

`scripts/smoke_queue.py --live` sent one read-only planning request through the real
Markdown queue and detached scheduler. It completed with no file edits in 27.070
seconds. Reported usage: 37,034 input tokens, 24,086 cached input tokens and 554 output
tokens. [Sanitized results](phase2-live-smoke.json) are committed. The initial caller
only monitored completion; a separate service and worker executed the task.

This is live planning verification, not live verification of arbitrary application
changes or Git provider publishing. Monitoring itself makes no model calls. No token
savings or semantic conflict-freedom claim is made.

## Review

Independent read-only review initially found missed terminal controls, existing-MR
update errors, unresolved queue revisions, stale admission races, dependency bypass,
stale reverted scope, misleading phase action wording, stale event windows and invalid
priority controls. Those findings were corrected with regressions and re-reviewed.
Final verdict: pass, no unresolved blocking findings in the reviewed scope.

Phase selection is deliberately a scope-narrowing action followed by a fresh plan and
explicit approval. The UI displays proposed revisions before acceptance. Dependency or
repository/base changes on materialized queue tasks require a new explicit ID.

## Browser limits

Browser visual testing was attempted. The browser access host was unavailable and
native Chrome access returned “Computer Use permissions are not granted.” Consequently,
layout, keyboard interactions and browser rendering were not visually verified. Real
HTTP tests verified authentication, Host/Origin checks, CSRF, live persisted-state polls,
latest event windows, code diffs and lifecycle. JavaScript syntax was checked with Node.

The first full run inside the outer sandbox failed only where loopback socket binding
was denied. The approved outside-sandbox HTTP and combined runs passed. No unrelated
process was stopped to resolve a port conflict.

## Installed outcome and remaining configuration

The existing installer added `$dashboard` and `$queue` global links. The personal
local dashboard was started at `http://127.0.0.1:47831`; use `work dashboard` to obtain
its authenticated private URL. No personal queue was imported and no application
implementation was started. Test services used disposable private runtimes; the test
UI was stopped and the live smoke scheduler was stopped after completion.

Before real implementation, configure actual project validation commands. External
planning directories/dashboard document registration require trusted project aliases
and queue roots. Optional publishing requires existing gh/glab authentication and
trusted authorization. Optional OS notification wrappers and native/CASS memory remain
user-configured. See [daily usage and configuration](dashboard-queue.md).
