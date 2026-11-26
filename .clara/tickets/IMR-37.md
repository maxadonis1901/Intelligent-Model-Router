---
id: IMR-37
title: Laya training data and truncation rule
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step3, model]
epic: IMR-7
depends_on: [IMR-35]
rank: i081
created: 2026-11-25T21:02:16Z
updated: 2026-11-26T00:38:12Z
started: 2026-11-26T00:35:47Z
---

Brief: docs/SPEC.md, Step 3. One case per prompt, two questions (choice over 15 types, score), soft targets if supported, start+end truncation to 512 tokens shared with both libraries.

## Acceptance criteria

- [x] Tests cover the conversion and truncation
- [ ] laya-train --dry-run passes

## Handoff

Converter imr_training.model.laya_data + truncate.keep_ends/fit_text, 13 tests incl. Laya's own target_from_gold accepting our rows. Remaining: laya-train --dry-run once the base checkpoint and a built file exist.
