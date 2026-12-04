# Independent review

Determine the requested scope: uncommitted changes, commit, branch comparison, supplied diff, or named feature. Include relevant untracked source files without exposing secrets. Read requirements, the complete scoped diff, surrounding behavior, actual validation evidence, applicable repository instructions, relevant project docs, and project-local skills that govern the changed area. Treat project guidance as evidence for conventions and intended contracts; current approved requirements govern desired behavior. A plan is context, not proof.

For a bare “review” request, inspect the current staged and unstaged working-tree changes and relevant untracked source files. If that scope is empty, compare the current branch with its merge base; if there is still no diff, say so. For quick implementation, review only the task's change against the Git state recorded before implementation, preserving unrelated existing work.

In the same review pass, check all four perspectives:

- **Bugs and behavior:** requirements, functional correctness, edge cases, errors, races, data integrity, and API or UI contracts.
- **Regressions:** affected callers, backward compatibility, migrations, integrations, and behavior that previously worked.
- **Security:** authorization, trust boundaries, input handling, data exposure, secrets, and dependency changes where relevant.
- **Project practice:** applicable `AGENTS.md` and scoped rules, relevant project docs and local skills, established architecture, meaningful tests, and documentation updates.

Use the changed code and its risks to decide how deeply to inspect each area. Do not skip a perspective merely because the user named another one. Report only concrete defects or a specific plausible failure scenario. Distinguish missing validation evidence or outdated docs from a confirmed code defect.

Each finding needs a stable ID, severity, blocking or suggestion status, file and line, evidence and failure scenario, expected versus actual behavior, and recommended fix. End with severity counts, unresolved blockers, validation limits, and one verdict: APPROVED, CHANGES_REQUESTED, or NEEDS_USER_DECISION. Do not approve unresolved blocking findings or unreviewed changes.

One fresh Sol/medium review pass is the default. Astra/high is used only when the current request explicitly asks for a high model or Astra. A standalone reviewer never edits. Quick implementation may use one final review after a bounded fix; do not treat later edits as reviewed without that pass.
