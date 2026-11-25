---
id: IMR-20
title: "Scaffold: project.json, shared type list, Python env and training package"
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
links:
  relates: [IMR-13]
rank: i049
created: 2026-11-25T21:02:11Z
updated: 2026-11-25T21:17:31Z
started: 2026-11-25T21:12:57Z
completed: 2026-11-25T21:17:31Z
---

Brief: docs/SPEC.md, Step 1. project.json with the A1 names. schema/types.json is the one shared type list. A .venv, a training/ package, ruff and pytest wired into scripts/check.sh.

## Acceptance criteria

- [x] project.json and schema/types.json exist and every later component reads the type list from schema/types.json
- [x] training/ installs into .venv and its tests run in scripts/check.sh
- [x] Lint runs in scripts/check.sh

## Handoff

Done: project.json, schema/types.json, training/imr_training/shared.py (the only reader of the type list), .venv (Python 3.12.9), ruff + pytest in check.sh.
