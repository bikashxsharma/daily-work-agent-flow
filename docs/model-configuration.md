# Model configuration

The signed-in `codex-cli 0.160.1` catalog checked on 2026-12-04 accepts the pinned models and reasoning efforts below. The newer GPT-6.2 models in official documentation were not returned by this local CLI catalog, so this setup keeps its available pins until local availability changes.

| Role | Profile | Model | Effort |
|---|---|---|---|
| Plan default | `dw-analysis` | `gpt-6.1-sol` | medium |
| Plan on explicit request | `dw-plan-high` | `gpt-6-astra` | high |
| Implement | `dw-code` | `gpt-6.1-sol` | medium |
| Quick implement | `dw-quick` | `gpt-6.1-sol` | medium |
| Review default | `dw-review` | `gpt-6.1-sol` | medium |
| Review on explicit request | `dw-review-high` | `gpt-6-astra` | high |

The launcher pins a phase's model and effort above project settings. `$review` in an existing chat launches a separate reviewer so its model and read-only access can actually change; the prose of a skill cannot switch the current parent session. “Use a high model” selects Astra for that review only. Quick implementation uses the same reviewer selection for its review phase.

One focused review pass is the default. A fix of blocking findings gets one final focused review; unchanged code does not get repeated passes. Search narrowly and pass only task-relevant evidence to the reviewer. These choices reduce token use without weakening the independence of the review.

Recheck availability with `python3.11 scripts/probe.py` before updating pins. Official [model selection guidance](https://developers.openai.com/api/docs/guides/model-selection) recommends GPT-6.2 Sol for everyday Codex work and Astra for demanding work; product availability can differ from the API catalog.
