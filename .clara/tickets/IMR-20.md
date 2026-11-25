---
id: IMR-20
title: "Scaffold: project.json, shared type list, Python env and training package"
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
links:
  relates: [IMR-13]
rank: i049
created: 2026-11-25T21:02:11Z
updated: 2026-11-25T21:12:57Z
started: 2026-11-25T21:12:57Z
---

Brief: docs/SPEC.md, Step 1. project.json with the A1 names. schema/types.json is the one shared type list. A .venv, a training/ package, ruff and pytest wired into scripts/check.sh.

## Acceptance criteria

- [ ] project.json and schema/types.json exist and every later component reads the type list from schema/types.json
- [ ] training/ installs into .venv and its tests run in scripts/check.sh
- [ ] Lint runs in scripts/check.sh
