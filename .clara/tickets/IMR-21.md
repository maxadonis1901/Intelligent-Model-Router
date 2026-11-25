---
id: IMR-21
title: Verify every source and its licence
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-20]
rank: i04h
created: 2026-11-25T21:02:11Z
updated: 2026-11-25T21:24:24Z
started: 2026-11-25T21:22:56Z
---

Brief: docs/SPEC.md, Step 1. Read each candidate source page today. Write data/SOURCES.md with URL, date, licence, republish-or-recipe-only, canary or no-training requests. Exclude LMSYS-Chat-1M and takedown datasets.

## Acceptance criteria

- [ ] data/SOURCES.md lists every source used with URL, date and licence
- [ ] Each source is marked "prompts may be republished" or "recipe only"
- [ ] Excluded sources are listed with the reason

## Handoff

Four research agents surveyed sources and licences; results land in the session scratchpad as sources-*.json. Next: verify, write data/SOURCES.md (data/* gitignored except SOURCES.md).
