---
id: IMR-32
title: Smoke test both judges on 100 prompts
type: task
status: todo
priority: p2
labels: [step2, labelling]
epic: IMR-6
depends_on: [IMR-30, IMR-31]
rank: i06x
created: 2026-11-25T21:02:15Z
updated: 2026-11-25T21:02:15Z
---

Brief: docs/SPEC.md, Step 2. After keys are in .env: 100 prompts on the normal API. Model ids, both distributions, Spearman, mean absolute gap, type agreement, ten examples with the biggest disagreements.

## Acceptance criteria

- [ ] Smoke report saved under artifacts/ with raw responses
- [ ] Cost logged in docs/EXPERIMENT-LOG.md
