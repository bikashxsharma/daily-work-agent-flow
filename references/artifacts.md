# Optional local plan files

Planning returns its proposed plan in chat by default. If the user explicitly asks to save it, keep the planner read-only and let an authorized writable coordinator save the exact completed Markdown through `scripts/artifact.py`. This helper writes under `.ai-workflow/features/<feature>/`, versions existing plans, rejects traversal and symlinks, and never overwrites a draft. Saving a plan does not approve implementation.

Do not create local artifacts for routine quick work. Preserve application source, tests, and feature documentation as ordinary visible Git changes.
