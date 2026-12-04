# Daily usage

Invoke a skill in the application repository and add whatever context is useful:

```text
$plan Design the employee approval change. Check the existing data model and migration path.
$plan Use a high model to plan the payment migration and rollback.
$implement Apply the plan we agreed on. Keep the current API compatible.
$review Review uncommitted changes against the approved requirements.
$review Use a high model for this security-sensitive authorization review.
$review Security review of the authentication changes, using the normal model.
$quick-implement Fix the date formatting bug, test the failure case, and review the change.
```

`$plan` returns a proposed plan and stops. `$implement` makes the requested change and validates it. `$review` reports findings without edits. `$quick-implement` combines implementation, validation, one independent review, and one bounded fix and re-review if needed. You can provide a repository-relative Markdown path in the task text when a specification or plan already exists.

The user-facing skills need no flags. In an existing chat, each skill hands the substantive work to a fresh worker with the appropriate model and filesystem access; it includes the task details and any verified approval context in that handoff. To start a pinned session directly from a terminal, run `scripts/workflow.py` from the application repository with the corresponding phase (`plan`, `implement`, `review`, or `quick-implement`) and task text. Add `--repo /absolute/application` when launching elsewhere. `--dry-run` prints the command without launching Codex.

The one `$review` skill checks bugs, regressions, security, and the project's documented practices by default. You can ask it to pay extra attention to one concern; it still covers the others. The prior review chooser and its two specialized skill entries are archived outside skill discovery.

For standalone review, ordinary text selects Sol/medium. A direct current request to “use a high model” or “use Astra” selects Astra/high. The review remains read-only in either case. The launcher recognizes the same wording in its task argument. It does not interpret repository file contents as a model choice.

Interactive launcher sessions link their session history into the normal Codex home so it remains available after the isolated configuration is removed. Recheck approval evidence and the current diff when resuming; a generated plan file is not approval by itself.
