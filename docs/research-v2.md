# V2 audit and capability research

Checked 2026-12-17. This records observed capabilities and design decisions;
upstream documentation can describe features newer than a particular client.

## Existing implementation

The original repository contained four skills, four native agent definitions,
six profiles and about 899 lines of Python. The launcher pinned model and
sandbox settings, isolated external configuration, and offered explicit MCP
opt-in. Installation used owned symlinks with conflict preflight. Artifact
helpers safely versioned optional local plans. These working components remain
compatible. There was no durable task manager, memory retrieval, automatic
worktree isolation, provider adapter, or deterministic review gate. The original
quick workflow's correction loop existed only as instructions.

Preserve model choices, permission separation, safe subprocess argv, installer
ownership checks, artifact safeguards and tests. Add a small standard-library
engine rather than replace them with a framework. Consolidate daily workflows
behind one engine; retain old launchers for compatibility. Avoid repeating full
reference documents in each phase or passing full conversation histories.

## Native Codex findings

Local CLI reports `codex-cli 0.160.1`. Read-only capability commands executed:
`codex --help`, `codex exec --help`, `codex features list`, `codex debug --help`.
They establish `exec --json`, `--output-schema`, `--output-last-message`, image
attachments, stdin prompts, resume/fork, `--worktree`, and `--ignore-user-config`.
`--ephemeral` explicitly disables session persistence. Feature listing reports
memories stable but disabled in this user's current configuration; multi-agent,
hooks and worktrees are stable and enabled. Feature presence does not establish
successful inference, hook execution, or native learning.

Official [skills guidance](https://developers.openai.com/codex/skills) supports
instruction packages with optional scripts. Keep primary skills short and load
details only when needed. The same script-backed entry works from CLI and
extension chats; a skill cannot change its parent chat's working directory,
model, or permissions.

[Subagents](https://developers.openai.com/codex/subagents) support parallel
delegation and collecting results. Native role defaults are not sufficient proof
of read-only access under inherited overrides. Use separate read-only processes
for enforced autonomous reviews; one writer owns each isolated task.

[Worktrees](https://developers.openai.com/codex/app/worktrees) support independent
chats in one project. Deterministic Git worktrees remain the portable choice for
durable task IDs and recovery across CLI and extension surfaces. Do not promise
that a running extension chat transparently moves to a newly created worktree.

The [configuration reference](https://developers.openai.com/codex/config-reference)
documents memory generation/use controls and delayed extraction/consolidation.
It also documents native command/MCP lifecycle hooks, including SessionStart,
UserPromptSubmit, PreToolUse, PostToolUse, PreCompact, Stop and additional events.
Do not infer identical event support across Claude Code, Codex CLI, extension,
and cloud runtimes. V2 does not depend on hooks. Native memory is optional and
uses persistent repository-specific homes; it is not guaranteed to learn from
every worker or immediately after a task. Keep deterministic task capture
separate from native learning. Do not share a global native memory store across
confidential repositories by default.

## Evaluated memory integrations

| Candidate | Verified evidence and trade-off | Decision |
|---|---|---|
| [CASS](https://github.com/Dicklesworthstone/coding_agent_session_search) | Active repository; README labels it alpha and MIT plus OpenAI/Anthropic rider. Local Rust CLI indexes coding histories. Its documented lexical search supports workspace filters, bounded robot JSON, deadlines, and `--no-maintenance`. License rider needs assessment before organizational redistribution. | Optional existing-binary adapter; no install, watcher, indexing or model download. Fail closed on incompatible output or unidentified workspace. |
| [AgentMemory](https://github.com/rohitg00/agentmemory) | Active Apache-2.0 repository with Codex plugin/MCP integration. README requires a running server, hook trust and client-specific setup; capture compatibility depends on runtime. | Not a default dependency: daemon/plugin lifecycle adds complexity beyond the personal workflow's needs. |
| [Claude-Mem](https://github.com/thedotmack/claude-mem) | Active Apache-2.0 repository now explicitly supports Codex; earlier Claude-only assumptions are outdated. It runs a companion summarizing agent and provides cross-session retrieval. | Not installed: additional capture runtime and inference costs need a separate evaluation. |

Maintenance assessment is limited to repository activity and current documented
integration, not a security audit or assurance of future maintenance. Neither
third-party memory product was installed or benchmarked. Their claimed token
savings are not measurements of this workflow. Actual token overhead is
unmeasured; CASS output caps are approximate, not tokenizer guarantees.

## Chosen memory boundary

Use SQLite for structured tasks and compact, source-linked episodic memory;
native learning is opt-in. Explicit personal preferences may be global;
automatic capture remains repository-scoped and never promotes one-off behavior
into a preference. Records carry evidence confidence, recency and source.
Corrections replace obsolete text; forgetting deletes it. A private local
directory and per-operation SQLite transactions support concurrent tasks.
Lexical ranking avoids a custom vector database or external provider. Missing
historical evidence must be reported honestly. CASS supplements existing history
only when configured and installed; it does not invent inaccessible chats.

Credential-pattern redaction is defense in depth, not a complete secret or
production-data detector. Store concise sanitized summaries; never submit raw
production payloads. SQLite secure deletion does not erase filesystem snapshots,
backups, original sessions, or the independent native/CASS stores. Each store's
deletion controls must be applied separately. Retrieval targets are approximate
and count serialized metadata as well as text. No token-savings claim is made.
