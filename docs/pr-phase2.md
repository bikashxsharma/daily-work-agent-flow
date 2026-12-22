# Add a local dashboard and autonomous Markdown task queues

Extends the existing workflow engine and SQLite task store with a detached global
scheduler, shared execution limits and Markdown task registration. Tasks retain their
existing worktree, approval, validation, independent-review, memory and publishing gates.

Adds an authenticated loopback dashboard with task/queue controls, live persisted
activity, plans, diffs, validation and observed usage. Queue revisions require explicit
resolution; dependencies wait for actual changes in their selected base. UI shutdown
preserves active development workers.

Validation: 125 distinct tests passed across the combined, final queue and legacy
suites; real detached Codex planning passed; independent final review passed. Browser
visual testing was blocked by host permissions. Models/providers are simulated in
automated integration tests; no external MRs were created by tests. See
`docs/phase2-verification.md` for exact coverage and limitations.

Uses Python standard library and static browser assets, with no new package dependencies.
