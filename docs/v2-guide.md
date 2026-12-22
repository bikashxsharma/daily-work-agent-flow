# Daily guide and configuration

## Codex and VS Code

Use `$fix` with text, a pasted stack trace, `@bug-report.md`, or an attached image.
Use `$feature @requirements.md` for substantial work; specify an individual phase
in the request when desired. `$plan` and `$review` are read-only application phases.
The parent chat invokes the same engine as the terminal. It does not silently move
your existing editor session into a new workspace. Open the returned worktree when
you want to inspect or edit it. Chat images without a local file path require the
parent to provide observations; the worker cannot receive a nonexistent file.

For an MR/PR URL, the parent can retrieve evidence through an authorized connector.
The engine does not download arbitrary URLs. Local review compares the supplied
scope/base and current files; fetch a remote branch explicitly before reviewing it.

## Trusted configuration

Runtime defaults to `~/.local/share/daily-work`, overridable by `DAILY_WORK_HOME` or
`--home`. Keep it outside application repositories, private (mode 700), and off shared
or cloud-synced storage. Configuration is `config.json` inside that directory.
The first task creates it indirectly by creating the runtime directory; the config
file itself is user-managed and optional. Example, replacing commands with your
project's checks:

```json
{
  "checks": [["python3.11", "-m", "unittest", "discover", "-s", "tests"]],
  "correction_rounds": 2,
  "memory_enabled": true,
  "native_memory": false,
  "auto_publish": false,
  "auto_fetch": false,
  "auto_commit": false,
  "auto_push": false,
  "repositories": {}
}
```

Checks are optional; without them the workflow still runs its built-in diff check
and independent review. Relevant `documents/`, `document/`, `document.md`,
`skills/`, `skill/`, and `skills.md` paths are read when present. Sentry and dotenv
relocation are not prerequisites. Prefer repository overrides for checks. Keys under
`repositories` are the absolute
Git common-directory path (from `git rev-parse --git-common-dir`, resolved from the
repository). Worktrees therefore share the same repository policy and memory identity.
Repository files never silently replace the trusted orchestration configuration.

For unattended Git delivery, set `target_branch` and `auto_fetch`, `auto_commit`,
`auto_push` to `true` in the intended repository's private configuration. Fetch
updates `origin/<target_branch>` before an isolated task starts and uses it as the
default base. Current-branch tasks fetch but keep local HEAD as the base; they do
not merge or rebase. After validation and independent review, the engine commits
and pushes the task branch. It refuses to push `main`, `master`, the configured
target, or names in `protected_branches`. It never merges. Failed Git access stops
without a credential prompt. A failed fetch stops before task creation; a failed
push leaves a resumable task. For a queued fetch failure, repair access and run
`work queue refresh QUEUE_ID`.

For example, after replacing the Git directory path and target branch with your
project's values, the per-repository entry in `config.json` can be:

```json
"repositories": {
  "/absolute/path/to/application/.git": {
    "checks": [["npm", "test"]],
    "target_branch": "master",
    "auto_fetch": true,
    "auto_commit": true,
    "auto_push": true
  }
}
```

Find the Git directory with `git rev-parse --path-format=absolute --git-common-dir`
from the application repository. Use its actual check command. No setting here
enables merging or draft MR creation.

Dotenv files do not block workers. Workers are instructed not to open them.
The host's sandbox may still require approval for Git metadata or network access,
independently of this workflow's worker policy.

Additional controls: `base` (default local `HEAD`), `setup` (argv arrays run in each
new worktree), `check_timeout`, `setup_timeout`, `worker_timeout` (seconds), and `model`.
Native model defaults come from the retained profiles. No model is silently upgraded.
Commands use argv arrays, never interpolated shell strings. If a shell script is
required, explicitly configure the trusted script as a command.

Setup is where project dependency initialization and task-specific resources belong.
Do not blindly copy `.env` or credentials. Allocate distinct ports/databases explicitly
in your trusted setup. This release does not automatically allocate shared resources.
A setup failure preserves the task; inspect partial effects before retrying.

## Memory and privacy

SQLite stores working state and automatically captures completed task summaries as
episodic evidence. Retrieval ranks bounded lexical matches and recency within the
repository, plus explicitly global preferences. It does not invent missing history or
infer a permanent preference from a single action. Native Codex learning is opt-in via
`native_memory`; it uses persistent repository-specific Codex homes. Memory generation
is asynchronous and eligibility-dependent, not guaranteed after every task.

Common credential patterns are redacted; arbitrary sensitive production data cannot
be detected reliably. Sanitize inputs yourself. Native Codex transcripts and worker
logs may contain tool output, so treat the entire runtime as private. Forgetting a
structured memory is not deletion of source transcripts, backups or a CASS index.
Native memory uses Codex's own controls; do not directly manipulate its internal DB.
CASS is an optional separately installed tool, not a required service or automatic
machine-wide indexer. See the [research notes](research-v2.md).

## Publishing

Use authenticated `gh` for GitHub or `glab` for GitLab. Add `auto_publish: true`,
`target_branch` and, for self-hosted or ambiguous remotes, `provider: "gitlab"` or
`"github"` to the trusted repository configuration. Enabling this authorizes draft
publication after checks and independent review. Only assigned isolated `work/`
branches publish. The adapter checks for an existing MR/PR before creating another.
It never merges, force-pushes, deploys or publishes from a current-checkout task.

No provider authentication is installed by this repository. This development machine
has `glab`, but `gh` was absent at audit time. The delivery PR was created through GitHub’s API using the existing Git credential
helper; this one-time delivery fallback is separate from the workflow’s gh adapter.

## Recovery and migration

`work status` lists tasks. `work resume ID` uses the stored plan and worktree.
Ambiguous matches list candidates. Skills can interpret "yesterday's payroll work"
using status/recall evidence; the CLI itself uses task ID/title matching, not a date
parser. Changed content invalidates approval/review. Retry exhaustion preserves work
and reports findings; inspect them rather than claiming success.

`--prepare-only` creates the task/specification without running a model.
`--current` explicitly opts into the current checkout and requires a clean checkout
for implementation. The default isolated path excludes unrelated dirty files.
No automatic fetch is performed; choose and update the intended base yourself.
`work clean ID` removes only a clean eligible completed worktree, preserving branch
and task history. Dirty worktrees are refused. No force removal occurs.

Install preview is safe and repeatable. Existing skills that conflict are preserved.
Only if you want to replace old review variants, use `--unify-review --apply`; it
archives them under `~/.agents/retired-skills/review-unified-*`. Restore a chosen
archive with `scripts/install.py --restore-review PATH --apply`.
Uninstall owned links with `scripts/install.py --uninstall --apply`; private task
and memory data remain intact. To roll back source changes, use a separate checkout
of the prior version and deliberately reinstall its owned links after uninstalling
v2 links. Do not delete runtime data as part of repair.

## Known boundaries

Direct tasks remain foreground by default. The [Phase 2 service](dashboard-queue.md)
adds detached scheduling, queues and dashboard controls. There is no transparent VS
Code chat relocation, automatic shared-resource allocator or team access-control service. Use separate tasks for separately approved phases. Native
personal memory is repository-isolated; portable explicit preferences live in the
structured memory layer. Auth-file references are supported; installations using
only keychain authentication may require authenticating the isolated Codex home.
Legacy `workflow.py --exec` stays ephemeral for compatibility.

## Inspecting and maintaining memory

```sh
work inspect DW-…
work remember "Prefer existing utilities over new dependencies"
work remember "Keep final responses concise" --global-preference
work recall "existing utilities"
work correct 12 --text "Prefer the project's date utility"
work forget 12
work memory-disable
work memory-enable
work memory-rebuild
work recall "payroll" --cass
```

Global preferences require explicit `--global-preference`; normal records remain
repository scoped. `memory-disable` disables the structured store, not native Codex
memory or CASS. `memory-rebuild` rebuilds SQLite indexes over retained records; it does
not recover deleted data or crawl transcripts. `--cass` requests historical search
from an already installed/indexed CASS instance, with an exact workspace filter.
Use CASS's own documented controls to index or erase its independent history.

After an interrupted writer, inspect the worktree and `work inspect ID` before
`work resume ID --retry-interrupted`; this explicitly authorizes retrying an ambiguous
write phase. After partial setup, inspect its effects and use `--setup-complete` only
when setup is actually complete. Finished implementation proceeds to its saved
validation/review phase. `--json` exposes the full sanitized task record, including
master specification, plan, checkpoints and metrics, when needed.
