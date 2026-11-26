---
id: IMR-30
title: Resumable batch pipeline with a fake judge
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step2, labelling]
epic: IMR-6
depends_on: [IMR-28, IMR-29]
rank: i06h
created: 2026-11-25T21:02:15Z
updated: 2026-11-26T00:04:42Z
started: 2026-11-26T00:04:42Z
---

Brief: docs/SPEC.md, Step 2. Batches of about 2,000 per judge, manifest at artifacts/labels/manifest.json written atomically at creation, raw results kept, retry once outside the batch, LABEL_BUDGET_USD hard cap. Status, submit and collect commands. A fake judge.

## Acceptance criteria

- [ ] A simulated crash mid-run followed by a resume never resubmits a running or finished batch
- [ ] The spend cap stops a run that would exceed it
- [ ] The three commands are documented
