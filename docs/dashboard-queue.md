# Dashboard and autonomous Markdown queues

## Upgrade and start

From the workflow repository (not an application):

```sh
python3.11 scripts/install.py
python3.11 scripts/install.py --apply
python3.11 scripts/validate.py --installed
work doctor
work dashboard
```

The installer discovers and links `$dashboard` and `$queue` centrally. No per-project
installation or new third-party dependencies are required. Default UI address:
`http://127.0.0.1:47831`. Use the private URL printed by `work dashboard`; its fragment
authenticates the local browser session. Do not share that URL. `--no-open` prints it
without opening a browser. `--port 47832` selects another loopback port.

```sh
work dashboard status
work dashboard stop
work dashboard restart --port 47831
work service status
work service stop
```

UI shutdown preserves the scheduler and workers. Service shutdown stops scheduling,
preserving active workers and their changes. Start it again with `work service start`.
No process is killed to free an occupied port. There is no boot-time autostart agent;
after a machine restart, start the service to reconcile persisted state. Interrupted
writers require inspection rather than automatic replay.

## Daily use

In any application repository:

```text
$queue @TODO.md
$dashboard
$status
```

Or in the terminal:

```sh
work queue TODO.md --dry-run
work queue TODO.md
work queue TODO.md --max-workers 3
work queue status
work queue pause Q-…
work queue resume Q-…
work queue refresh Q-…
work queue retry Q-…
work queue stop Q-…
work status --all
work fix "Fix pagination" --background
```

Queue commands without an ID affect all registered queues. Pause/stop prevents new
queue scheduling; active task operations continue. To pause/cancel an individual task
at its next safe engine checkpoint, use the dashboard or `work task DW-… pause` /
`work task DW-… cancel`. Cancellation never discards source changes. The scheduler
releases a slot when a task waits for approval, fails, blocks or reaches a checkpoint.

Minimal TODO.md:

```markdown
# Today's work
- [ ] Fix employee pagination after editing.
- [ ] Fix missing attendance translations.
- [ ] Investigate Sentry error in @bugs/sentry.md.
```

See [simple](../examples/TODO.md), [advanced](../examples/TODO-advanced.md) and
[dependencies](../examples/TODO-dependencies.md) examples. Referenced files must exist.
Plain Markdown is parsed deterministically; it is never executed as a command.
Completed checkboxes, fenced code and comments are ignored for new execution.

## Projects, references and dependencies

A document within a Git repository selects that repository. An external document can
use the active application's context or an explicit trusted alias:

```sh
work queue ~/todos/hrms.md --project hrms
```

Extend the existing private `~/.local/share/daily-work/config.json`:

```json
{
  "max_workers": 3,
  "projects": {"hrms": "/absolute/path/to/hrms"},
  "queue_roots": ["/absolute/path/to/todos"],
  "repositories": {
    "/absolute/path/to/hrms/.git": {
      "checks": [["npm", "test", "--", "--runInBand"]],
      "exclusive_resources": ["hrms-development-database"]
    }
  }
}
```

Use real project-specific validation commands, not this illustrative command blindly.
Dashboard document registration is restricted to configured `queue_roots` or project
roots. CLI document selection is explicit. References resolve inside the document's
folder or associated project, with traversal/symlink boundaries enforced. Unknown
aliases, missing references, duplicate IDs and cycles appear as validation errors;
independent valid siblings may run.

Optional metadata: ID, Type, Priority (`urgent`, `high`, `normal`, `low`), Depends-On,
Reference(s), Project, Base, Acceptance-Criteria. Project names are aliases, not
executable policy. Use explicit IDs for tasks whose titles you may edit.

Dependencies wait for actual prerequisite commits to be ancestors of the chosen base.
An MR being created is insufficient. Update the local base through your normal Git
workflow after merge; the next scheduler pass rechecks ancestry. No automatic fetch,
merge or stacked-branch creation occurs. Read-only prerequisite completion can release
its dependents without introducing code changes.

## Approval, controls and revisions

Open a task's Plan tab to inspect its plan, specification and approval history. Approve
binds the plan and repository checkpoint. Additional instructions are persisted and
delivered between operations; material scope changes invalidate approval and replan.
`select phase` narrows the request and replans: inspect and approve the resulting
phase-specific plan before implementation. This two-step flow avoids pretending that
an arbitrary slice of a prose plan is already a verified execution contract.

```sh
work task DW-… approve
work task DW-… instructions --text "Reuse the existing date utility"
work task DW-… select_phase --phase 1 --text "Implement API changes only"
work task DW-… validate
work task DW-… review
work task DW-… publish
```

Only valid actions are accepted or displayed. Draft publishing still requires trusted
`auto_publish` configuration and provider authentication; no merge or deployment occurs.
A revision of an existing open MR receives a fresh validation/review before branch
update. Closed or merged MRs require a new task. Retry preserves worktree and publication
identity. For an interrupted writer, inspect it and use the explicit recovery command
`work resume ID --retry-interrupted`; never blindly retry a partially executed operation.

Queue refresh/watch imports new tasks. Changed existing entries become pending revisions,
blocking pending execution until explicitly resolved in the queue view or with:

```sh
work queue accept_revision Q-… --item TASK-ID
work queue reject_revision Q-… --item TASK-ID
```

Pause active execution before accepting a revision; the existing worktree and task
identity are preserved and changed scope invalidates approval. Removing a line never cancels
running work. Queue documents stay read-only unless you explicitly add `--sync`.
Synchronization checks the document hash and uses atomic replacement; conflicting edits
are preserved for a refresh. Only completed/read-only or MR-created task outcomes check
boxes; ready-for-MR work remains unchecked. Queue status writes are never Git-committed.

## Limits, privacy and observation

All tasks using the v2 Engine share one global execution limit, default three. Lowering
it affects new admissions without killing active workers. Legacy `workflow.py` sessions
are compatibility launchers outside this scheduler; use `work`/new skills for managed
concurrency. Nested workers are disabled in managed Codex calls. Explicit overlapping
source paths found in investigated plans and configured exclusive resources serialize
conflicts; this does not prove semantic compatibility between otherwise independent work.

Trusted limits include `max_workers` (1–16), `correction_rounds`, `worker_timeout`,
`check_timeout`, `setup_timeout`, `max_task_tokens` (observed usage before the next worker),
`retention_days` (default 30) and `scheduler_log_bytes` (default 2,000,000). Token budgets
are admission checks, not hard provider billing caps; an in-flight turn can exceed them.
The trusted `max_queue_tasks` setting can lower the per-document cap (1–500);
the parser accepts at most 500 checkboxes. No model calls are used for
monitoring or parsing. Dashboard updates poll persisted state every three seconds.

The UI shows reported usage, real stages and events, not invented percentages or model
reasoning. Logs are bounded/sanitized summaries. Raw Codex event files stay private and
are never exposed as an unrestricted log browser. Diff inspection includes untracked
files and is size bounded. Existing pre-extension tasks may lack timeline/usage fields.

Local notifications are optional through trusted `notification_command` argv. The
service appends task ID, title and status; choose a trusted wrapper for macOS notifications
or `notify-send` on Linux. Notification delivery is deduplicated and failure never changes
a task's result. The dashboard itself shows attention states without external services.

The HTTP server binds only 127.0.0.1, authenticates data requests, validates Host/Origin,
requires a mutation token and renders untrusted text with DOM text nodes. No filesystem
browser, shell-command API, remote bind option or Markdown HTML execution is provided.
The token lives in the private runtime and browser session storage. Anyone with access
to your user account/runtime may access the dashboard; it is not a multi-user boundary.

## Rollback

Stop the UI and scheduler, allow active workers to finish, and preserve the private
runtime. Uninstall owned links using `scripts/install.py --uninstall --apply`, then
switch to the prior source version and reinstall its links. New SQLite tables are
additive; do not delete the database. Old engine versions cannot manage new queue
records. Do not downgrade while workers are active. Worktree cleanup remains
`work clean ID`, which refuses dirty or ineligible worktrees.
