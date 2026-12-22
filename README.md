# Daily work agent flow

Give it a bug, a feature, or a Markdown task list. It plans the work, makes changes
in a separate Git working folder, runs your checks, and asks another agent to review.
You can follow everything in a local dashboard.

## How it works

```mermaid
flowchart TD
    A[Your request or TODO.md] --> B[Read relevant memory and make a plan]
    M[(Local memory)] -. Relevant past work .-> B
    B --> C[Ask for approval when required]
    C --> D[Implement in a separate branch and folder]
    D --> E[Run project checks]
    E --> F[Independent agent review]
    F --> G[Changes ready for you]
    G -->|Save a summary| M
```

- **Your current checkout stays on its branch by default.** Each implementation gets its own Git worktree; use `--current` to work in the branch open in your editor.
- **Significant features and high-risk changes wait for approval.** Read and approve the plan in the dashboard.
- **Failed checks or review findings trigger corrections**, up to two rounds by default. Unresolved problems stop for your attention.
- **Publishing is optional.** Draft PR/MR creation requires configuration. Nothing merges or deploys automatically.
- **Git delivery is configurable per project.** A trusted setting can fetch the base and commit/push a reviewed task branch.

## How it remembers

It saves local records in `~/.local/share/daily-work/`. They survive closing the chat
or restarting your computer.

| What it saves | What you get |
| --- | --- |
| Task, plan, working folder, and progress | Resume work without starting over |
| Summaries of completed tasks | Relevant past work helps with the next task |
| Preferences you explicitly save | Reuse your instructions |

Memory stays separate for each repository. Only preferences you explicitly mark
as global carry across projects. It retrieves small, relevant summaries; it does
not remember every conversation. SQLite handles storage locally—no database server
is needed. Native Codex memory and CASS search are optional.

From your application repository:

```sh
work remember "Prefer existing utilities over new dependencies"
work recall "pagination"
work status
work resume TASK_ID
```

Replace `TASK_ID` with an ID shown by `work status`. After an interrupted code change,
inspect the saved work before retrying. [More memory and recovery controls](docs/v2-guide.md#memory-and-privacy).

## How to run

### 1. Install once

You need **Python 3.11+, Git, and Codex CLI signed in**.
From this workflow repository:

```sh
python3.11 scripts/install.py --apply
python3.11 scripts/validate.py --installed
```

If `work` is not found, add `~/.local/bin` to your shell's `PATH`.
Restart Codex or its VS Code extension to load the installed skills.

### 2. Optionally configure project checks

Add your application's test/check commands to
`~/.local/share/daily-work/config.json`, using the
[project configuration example](docs/dashboard-queue.md#projects-references-and-dependencies).
Use the commands your project actually runs. Without configured checks, the workflow
still runs its built-in diff check and independent review.

### 3. Start working

Open a terminal in **your application repository**:

```sh
work doctor
work dashboard
work fix "Employee list resets after editing"
# To edit the clean branch currently open in VS Code:
work fix "Employee list resets after editing" --current
```

`work dashboard` opens the local dashboard with an authenticated URL. Use that URL
to see plans, progress, changes, checks, and reviews.

You can configure project validation commands in the private runtime configuration.
The workflow runs them when present and always runs `git diff --check`. See
[configuration and recovery](docs/v2-guide.md). After reviewing a feature plan,
`work resume DW-… --approve` approves that stored plan at its repository checkpoint.

You can also use these skills in **Codex chat or the VS Code Codex extension**:

| What you want | Type in chat |
| --- | --- |
| Fix a bug | `$fix Employee list resets after editing` |
| Build a feature | `$feature @requirements.md` |
| Work in the branch open in VS Code | `$fix Fix pagination in my current branch` |
| Investigate and plan | `$plan Investigate approval delegation` |
| Review changes | `$review Review the current changes` |
| Open the dashboard | `$dashboard` |

### 4. Run a task list

Create `TODO.md` inside your application repository:

```markdown
- [ ] Fix employee pagination after editing.
- [ ] Fix missing attendance translations.
```

Then run:

```sh
work queue TODO.md --dry-run   # Preview the tasks
work queue TODO.md            # Start the queue
work dashboard               # Follow progress and approve plans
```

Or type `$queue @TODO.md` in Codex chat.

The queue runs up to **three tasks across all projects** by default. Queued work
continues after you close VS Code or the dashboard. Individual terminal tasks run
in the foreground; add `--background` to run them through the same scheduler.
After a computer restart, run `work service start` to reconnect to saved state.

## Need more detail?

- [Dashboard, queues, and project configuration](docs/dashboard-queue.md)
- [Memory, recovery, and publishing](docs/v2-guide.md)
- [Example task list](examples/TODO.md)
- [Architecture](docs/phase2-audit.md) and [verification results](docs/phase2-verification.md)

Existing `$implement` and `$quick-implement` commands keep their older behavior in
the current checkout. See the [compatibility guide](docs/workflow-guide.md).
