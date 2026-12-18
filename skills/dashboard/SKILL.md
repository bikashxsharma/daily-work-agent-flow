---
name: dashboard
description: Open the authenticated local development dashboard across all managed repositories.
---

Resolve this skill's real workflow repository and run `python3.11 scripts/work.py
dashboard` there. It idempotently starts the UI and opens the default browser.
Return the local URL; keep its private token out of public documents or shared logs.
For explicit stop/status/restart requests forward that dashboard subcommand.
Stopping the UI preserves the scheduler and development workers. Respect host
permissions for local service startup; never kill a process occupying the port.
