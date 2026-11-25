---
id: IMR-2
title: Record the brief and start the repo
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step0]
epic: IMR-1
rank: i009
created: 2026-11-25T21:02:03Z
updated: 2026-11-25T21:10:56Z
started: 2026-11-25T21:02:39Z
completed: 2026-11-25T21:10:56Z
---

Brief: docs/SPEC.md, Part B3. Save the brief, git init, .gitignore, the records, and scripts/check.sh (Part E.6).

## Acceptance criteria

- [x] docs/SPEC.md holds the whole brief unchanged, with Part E
- [x] .gitignore covers .env, data/, artifacts/, model files and caches
- [x] docs/PROGRESS.md, docs/DECISIONS.md and docs/EXPERIMENT-LOG.md exist
- [x] scripts/check.sh runs every suite that exists and fails if any fail

## Handoff

Done: SPEC saved with Part E, git init on main, .gitignore, PROGRESS/DECISIONS/EXPERIMENT-LOG, scripts/check.sh (JSON parse + records present; suites get added as packages appear).
