---
id: IMR-22
title: Cleaning, wrapping and dedupe with tests
type: task
status: todo
priority: p2
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-20]
rank: i04p
created: 2026-11-25T21:02:12Z
updated: 2026-11-25T21:02:12Z
---

Brief: docs/SPEC.md, Step 1. English filter, 6,000-character cap keeping start and end, empty and duplicate removal, near-duplicate check, PII and toxic/redacted filters for real-user sources, instruction wrapping with several phrasings, multiple-choice formatting.

## Acceptance criteria

- [ ] Each function has unit tests on small fixtures
- [ ] Tests pass in scripts/check.sh
