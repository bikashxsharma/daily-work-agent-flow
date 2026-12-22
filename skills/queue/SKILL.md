---
name: queue
description: Import and run a Markdown task queue through the shared background scheduler with up to three global workers.
---

Read [queue operation](../../references/queue.md). Use the task document after
`$queue` as the selected local Markdown path. Forward status, pause, resume,
refresh, retry or stop to the same CLI. The scheduler owns execution; do not
spawn a competing pool of agents in this conversation.
