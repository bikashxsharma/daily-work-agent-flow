# Daily development workflow

Four skills for the work you do most often:

| Skill | Result |
|---|---|
| `$plan` | Investigate and propose a plan; no project edits. |
| `$implement` | Make an approved or clear requested change and validate it. |
| `$review` | Check bugs, regressions, security, and project practices; no edits. |
| `$quick-implement` | Implement, validate, and independently review one bounded change. |

Add normal text after the skill name. No flags are needed:

```text
$plan Add approval delegation to the employee workflow
$implement Apply the approved approval-delegation plan
$review Review the current uncommitted changes
$review Use a high model to review the authorization and migration changes
$quick-implement Fix employee date formatting and review the fix
```

Planning and review use **Sol/medium** by default. Saying “use a high model” or “use Astra” in the current request selects **Astra/high** for that read-only phase. Implementation and quick implementation use Sol/medium when launched through the script. A skill mention alone cannot change the current chat's model, so read-only phases use a separate launcher worker.

From an application repository, you can also launch a pinned session directly:

```sh
python3.11 "$HOME/agents/daily-work-agent-flow/scripts/workflow.py" plan 'Add approval delegation'
python3.11 "$HOME/agents/daily-work-agent-flow/scripts/workflow.py" implement 'Apply the approved plan'
python3.11 "$HOME/agents/daily-work-agent-flow/scripts/workflow.py" review 'Review current changes'
python3.11 "$HOME/agents/daily-work-agent-flow/scripts/workflow.py" quick-implement 'Fix and review date formatting'
```

The launcher treats “use a high model” in a review request as a model choice. Its internal `--high-model` option is available for automation; you do not need it for normal use. Planning and review have enforced read-only filesystem permissions. Implementation sessions use workspace-write. External connectors are off by default.

## Setup

The files in this repository are the source of truth. The installer links the four skills, four native agents, and six profiles into your Codex home. It retires only symlinks owned by the previous six-skill layout; it preserves unrelated files and global configuration.

```sh
python3.11 scripts/install.py          # Preview
python3.11 scripts/install.py --unify-review --apply  # Archive old review variants and apply
python3.11 scripts/validate.py         # Files and links
python3.11 scripts/validate.py --live  # Codex discovery and profile checks
python3.11 scripts/test_setup.py       # Isolated behavior tests
```

See [daily usage](docs/daily-usage.md), [workflow boundaries](docs/workflow-guide.md), [model choices](docs/model-configuration.md), and [validation](docs/validation.md).
