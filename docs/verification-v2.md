# V2 verification

## Reproduce

```sh
python3.11 scripts/test_setup.py
python3.11 -m unittest discover -s tests -v
python3.11 scripts/validate.py
python3.11 scripts/test_native.py
python3.11 scripts/smoke_v2.py
```

The first three are deterministic local checks. `test_native.py` invokes the installed
Codex OS sandbox without inference; running it inside an already restricted host
sandbox may require host approval. `smoke_v2.py` incurs one live planning model turn
in a temporary repository. It makes no external PR. Its printed temporary directory retains evidence for inspection; remove that disposable directory when finished.

## Observed results

- V1 baseline: 19 behavioral tests passed before edits and after installer changes.
- Native sandbox: all six profiles passed read-only/workspace-write and outside-write
  rejection checks using the installed CLI.
- Live capability probe: app-server discovery succeeded without inference; retained
  model names were present in the authenticated catalog.
- First live v2 plan: completed, 15.318 seconds, 35,062 input tokens, 23,123 cached input
  tokens, 253 output tokens. This includes native client context, not merely the task
  prompt. No token-savings claim follows from this single measurement.
- CASS retrieval and provider publication tests use controlled responses. CASS is not
  installed; no real external MR/PR was created for testing. Native memory generation
  was not tested because it is optional, asynchronous and disabled by default.

The initial live turn failed network routing inside the outer sandbox; the approved
retry outside that sandbox succeeded. The worker's own read-only sandbox remained
configured. Full-suite counts and final review disposition are recorded in the final
implementation report after correction and re-verification.

## Review coverage

Independent review found and prompted corrections for read-only mode escalation,
ambiguous file snapshot hashing, interrupted phase replay, Git hook execution,
inconsistent credential sanitization, missing memory controls, and ignored per-repo
worker settings. Regression tests cover these boundaries. A final re-review must
inspect corrected code before declaring completion.

No benchmark here establishes perfect isolation from malicious host configuration,
zero regressions, or reduced model cost. Skills and tests must be exercised in each
user's actual Codex client, authentication setup and application environment.

## Final correction pass

Final independent re-review: approved, no remaining blockers or suggestions.
The corrected live planner contract completed in 41.218 seconds with 35,289 input
tokens (23,325 cached), 381 output tokens and no file changes. A prior ambiguous
fixture correctly blocked; another attempt returned a nonzero worker exit with no
stderr. JSON-event diagnostic reporting was added and covered by a regression test;
the subsequent retained-evidence smoke passed. Live implementation/review/publishing
remain untested. The final combined local suite passed all 41 new tests in 50.062 seconds; all 19
legacy tests also passed. Source validation, compilation and git diff checks passed.
