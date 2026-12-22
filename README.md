# Daily development workflow

Start in Codex or the VS Code Codex extension:

```text
$work Fix employee pagination
$fix [pasted error or attached screenshot]
$feature @requirements.md — implement phase 1 only
$plan Investigate approval delegation
$review Review the current changes
$status
$resume DW-…
$recall payroll date formatting
```

`$work` selects the workflow. Fixes run in isolated Git worktrees with validation
and independent review. Significant features stop with a concrete plan for approval.
Your active checkout stays on its branch. `$implement` and `$quick-implement` remain
available with their legacy current-checkout behavior.

## Install or upgrade

Requires Python 3.11+, Git, and authenticated Codex. Tested CLI baseline: `0.160.1`.

```sh
python3.11 scripts/install.py          # Preview managed links
python3.11 scripts/install.py --apply
python3.11 scripts/validate.py
python3.11 scripts/validate.py --installed
```

The installer links skills, profiles, agents, and `~/.local/bin/work`. Add that
bin directory to PATH if needed, or use `python3.11 /path/to/scripts/work.py`.
It preserves unrelated files and reports conflicts. Restart the Codex client to
refresh skill discovery. No global installation is applied during development.

## Today's work

From the application repository:

```sh
work doctor
work fix "Employee list resets after editing"
work fix -i screenshot.png
work feature -i requirements.md -i screenshot.png
work plan -i specification.md
work fix -                          # Read multiline stdin
work status
work resume DW-…
work recall "payroll date formatting"
```

Before implementation, configure actual project validation commands in the private
runtime configuration. See [configuration and recovery](docs/v2-guide.md). Missing
checks stop the workflow with the plan preserved. After reviewing a feature plan,
`work resume DW-… --approve` approves that stored plan at its repository checkpoint.

Start another command while a feature waits for approval: each implementation task
has its own branch, worktree and durable state. The CLI runs in the foreground;
there is no hidden background scheduler. Open the returned worktree in VS Code to
inspect its files. Use `--base REF` when local HEAD is not the intended starting point.

Memory uses private SQLite records for previous requests and results, with bounded,
repository-scoped retrieval. Native Codex memory and CASS search are optional.
Draft GitHub/GitLab publication is disabled until enabled in trusted configuration;
no automatic merge or deployment occurs.

See [daily guide, configuration and limitations](docs/v2-guide.md),
[audit and architecture](docs/audit-v2.md), [capability research](docs/research-v2.md),
and [verification](docs/verification-v2.md). The older
[workflow guide](docs/workflow-guide.md) describes the compatibility commands.
