---
id: IMR-27
title: Build the dataset with one command and report it
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-23, IMR-24, IMR-25, IMR-26]
rank: i05t
created: 2026-11-25T21:02:14Z
updated: 2026-11-26T04:46:49Z
started: 2026-11-26T00:30:12Z
completed: 2026-11-26T04:46:49Z
---

Brief: docs/SPEC.md, Step 1. One command rebuilds everything from a fixed seed. Run it. Produce the Gate 1 report: grid table, counts per source, licences, synthetic share, redistributed cells, lengths, three samples per type. Log the run in docs/EXPERIMENT-LOG.md.

## Acceptance criteria

- [x] Exactly 30,000 prompts and 420 gold
- [x] A second run with the same seed gives identical output
- [x] Gate 1 report written from files the code produced

## Handoff

Built twice offline from all 80 sources: 30,000 prompts + 420 gold, identical sha256; docs/DATASET-REPORT.md and EXPERIMENT-LOG entry written.
