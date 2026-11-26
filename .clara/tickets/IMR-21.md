---
id: IMR-21
title: Verify every source and its licence
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-20]
rank: i04h
created: 2026-11-25T21:02:11Z
updated: 2026-11-26T00:28:49Z
started: 2026-11-25T21:22:56Z
completed: 2026-11-26T00:28:49Z
---

Brief: docs/SPEC.md, Step 1. Read each candidate source page today. Write data/SOURCES.md with URL, date, licence, republish-or-recipe-only, canary or no-training requests. Exclude LMSYS-Chat-1M and takedown datasets.

## Acceptance criteria

- [x] data/SOURCES.md lists every source used with URL, date and licence
- [x] Each source is marked "prompts may be republished" or "recipe only"
- [x] Excluded sources are listed with the reason

## Handoff

data/SOURCES.md is generated from training/imr_training/dataset/sources.py (python -m imr_training.dataset.build --sources-only); 80 sources, checked date, republish flag, 19 excluded with reasons.
