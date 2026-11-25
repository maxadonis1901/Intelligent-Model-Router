---
id: IMR-24
title: Template prompts and the 600 short agent prompts
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-20]
rank: i055
created: 2026-11-25T21:02:12Z
updated: 2026-11-25T23:44:39Z
started: 2026-11-25T21:22:55Z
completed: 2026-11-25T23:44:39Z
---

Brief: docs/SPEC.md, Step 1. Synthetic template prompts (component x framework x constraint) for thin types, capped at 30% of a type and marked synthetic. A hand-written list of at least 150 short context-dependent agent phrasings with light variation.

## Acceptance criteria

- [ ] At least 150 hand-written agent phrasings in the repo
- [ ] Synthetic rows are marked synthetic: true
- [ ] Tests cover the generators

## Handoff

Not started. Plan: 150+ hand-written short agent phrasings with per-group type/level hints, split by phrasing group so variants never cross splits.
