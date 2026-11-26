---
id: IMR-37
title: Laya training data and truncation rule
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step3, model]
epic: IMR-7
depends_on: [IMR-35]
rank: i081
created: 2026-11-25T21:02:16Z
updated: 2026-11-26T00:40:36Z
started: 2026-11-26T00:35:47Z
completed: 2026-11-26T00:40:36Z
---

Brief: docs/SPEC.md, Step 3. One case per prompt, two questions (choice over 15 types, score), soft targets if supported, start+end truncation to 512 tokens shared with both libraries.

## Acceptance criteria

- [x] Tests cover the conversion and truncation
- [x] laya-train --dry-run passes

## Handoff

laya-train --dry-run on 200 real prompts (placeholder labels, format check only) with the pinned base: 400 items, 0 skipped; state budget 401 tokens; Laya dropped 0 tokens after our start+end cut.
