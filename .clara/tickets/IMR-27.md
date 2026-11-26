---
id: IMR-27
title: Build the dataset with one command and report it
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-23, IMR-24, IMR-25, IMR-26]
rank: i05t
created: 2026-11-25T21:02:14Z
updated: 2026-11-26T00:30:12Z
started: 2026-11-26T00:30:12Z
---

Brief: docs/SPEC.md, Step 1. One command rebuilds everything from a fixed seed. Run it. Produce the Gate 1 report: grid table, counts per source, licences, synthetic share, redistributed cells, lengths, three samples per type. Log the run in docs/EXPERIMENT-LOG.md.

## Acceptance criteria

- [ ] Exactly 30,000 prompts and 420 gold
- [ ] A second run with the same seed gives identical output
- [ ] Gate 1 report written from files the code produced
