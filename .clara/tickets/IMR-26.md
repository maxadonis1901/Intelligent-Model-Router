---
id: IMR-26
title: Stratified split and gold set
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-25]
rank: i05l
created: 2026-11-25T21:02:13Z
updated: 2026-11-25T23:47:27Z
started: 2026-11-25T23:46:14Z
completed: 2026-11-25T23:47:27Z
---

Brief: docs/SPEC.md, Step 1. Train 27,000 / validation 1,500 / test 1,500 stratified by type and level, no near-duplicates across splits. Gold set of 420 (30 per type) outside the 30,000, gold/human-labels.csv and gold/INSTRUCTIONS.md.

## Acceptance criteria

- [ ] Tests cover the split and the cross-split near-duplicate rule
- [ ] gold/human-labels.csv has empty columns for two annotators
- [ ] gold/INSTRUCTIONS.md uses the judge rubric
