---
id: IMR-22
title: Cleaning, wrapping and dedupe with tests
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-20]
rank: i04p
created: 2026-11-25T21:02:12Z
updated: 2026-11-25T23:42:38Z
started: 2026-11-25T21:22:55Z
completed: 2026-11-25T23:42:38Z
---

Brief: docs/SPEC.md, Step 1. English filter, 6,000-character cap keeping start and end, empty and duplicate removal, near-duplicate check, PII and toxic/redacted filters for real-user sources, instruction wrapping with several phrasings, multiple-choice formatting.

## Acceptance criteria

- [ ] Each function has unit tests on small fixtures
- [ ] Tests pass in scripts/check.sh

## Handoff

Written: training/imr_training/dataset/{clean,wrap,dedupe,record}.py (English check, 6000-char cap keeping start+end, PII filter for real-user sources, SE HTML to text, 15 wrap kinds, MinHash LSH near-dup at 0.8). Next: tests with small fixtures, then complete.
