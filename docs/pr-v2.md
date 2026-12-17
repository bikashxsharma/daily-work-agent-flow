# Add durable daily workflows with isolated tasks and independent review

Development requests now use one shared engine from Codex skills and the `work`
CLI. Each implementation task receives a durable specification, isolated worktree,
risk-based approval gate, configured validation and independent read-only review.
Two bounded correction rounds preserve failures for explicit recovery.

Adds private repository-scoped SQLite memory, task inspection/resume, optional
native memory/CASS retrieval, and opt-in draft GitHub/GitLab publishing. Retains the
legacy launcher, profiles and skills. Installation remains a dry-run-first owned-link
operation with conflict preservation and rollback support.

Validation: legacy behavior tests, new isolated Git/worker simulations, source/link
validation, native Codex sandbox probes and a live planning smoke attempt. See
`docs/verification-v2.md` for exact final outcomes and limitations. No external MR
was created by tests; no global installation or third-party memory tool was applied.

Operational limits: foreground execution, configured project checks/setup, local-HEAD
default base, optional native memory eligibility and no automatic shared-resource
allocation. Provider publishing and CASS are simulated in tests, not live verified.
