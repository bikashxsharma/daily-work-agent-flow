# V2 implementation delivery

## Architecture and decisions

V1 had four instruction-driven skills, four agents, six pinned profiles and a safe
launcher, plus owned-link installation and artifact helpers. V2 retains these and
adds a shared standard-library Python engine, private SQLite task/memory stores,
Git worktrees and independent sandboxed phase workers. See the [audit](audit-v2.md)
and [research](research-v2.md) for evidence and evaluated alternatives.

The main decisions are persistent repository-specific worker homes, trusted external
configuration, two correction rounds, explicit approval tied to plan/repository state,
and foreground execution. Native memory and CASS are optional. No server, Docker,
custom vector database or mandatory cloud memory provider was added.

## Change inventory

Added `orchestration/engine.py`, `orchestration/memory.py`, six new primary/supporting
skills, `references/v2.md`, `scripts/work.py`, live smoke and deterministic benchmark
scripts, three test modules, and focused audit/research/configuration/verification docs.
Updated README, plan/review routing, installer, source validator and RPC deadlines.
No working legacy components were retired; model profiles and agent definitions were
preserved. Runtime task/memory data are outside application repositories.

## Verification

See [verification](verification-v2.md) for deterministic, simulated and live evidence.
The independent reviewer inspected the complete change and corrections, then approved
with no remaining blockers or suggestions. Source review is distinct from execution.
[Benchmark results](benchmark-v2.json) measure local preparation and retrieval only;
they establish no inference-token savings.

## Install and configure

```sh
python3.11 scripts/install.py
python3.11 scripts/install.py --apply
python3.11 scripts/validate.py --installed
work doctor
```

Installation adds owned skill/agent/profile links and `~/.local/bin/work`, preserving
unrelated configuration. It was previewed and tested in disposable homes; not applied
globally during development. Configure real project checks, optional setup and base in
private `config.json` before implementation. Publishing needs authenticated `gh` or
`glab` and trusted `auto_publish`, provider and target settings. Native memories/CASS
remain off unless chosen. See [configuration and rollback](v2-guide.md).

## Daily cheat sheet

| Goal | Codex | Terminal |
|---|---|---|
| Route work | `$work request` | `work work "request"` |
| Fix bug | `$fix request` | `work fix "request"` |
| Screenshot | `$fix [attachment]` | `work fix -i screenshot.png` |
| Feature | `$feature @requirements.md` | `work feature -i requirements.md` |
| Plan/review | `$plan` / `$review` | `work plan` / `work review` plus request |
| Tasks | `$status` | `work status` |
| Resume | `$resume DW-…` | `work resume DW-…` |
| Approve plan | Approve the displayed task scope | `work resume DW-… --approve` |
| History | `$recall payroll` | `work recall payroll` |

## Remaining boundaries

No unattended scheduler or transparent editor relocation. Shared database/port isolation
requires trusted setup. Separate tasks represent separately approved phases. Natural
language task resolution is performed by the Codex skill using status/recall; the CLI
uses ID/title matching. Native memory learning and CASS availability are not guaranteed.
Secret pattern redaction is not a DLP guarantee. Native transcripts need their own
retention/deletion controls. Full implementation/review and external provider actions
were simulated; live verification covers planning and native sandbox capabilities.

The consolidated PR is [draft PR #1](https://github.com/bikashxsharma/daily-work-agent-flow/pull/1).
Its title and body are in [pr-v2.md](pr-v2.md). The branch is
`feature/daily-agent-workflow-v2`. Initial Git credential discovery was blocked by
the workspace sandbox; the approved push and GitHub API publication succeeded using
the existing credential helper outside that sandbox. No CLI/plugin installation,
merge or deployment was needed.
