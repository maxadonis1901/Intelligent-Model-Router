---
id: IMR-29
title: Judge prompt, strict parser and label combiner
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step2, labelling]
epic: IMR-6
links:
  relates: [IMR-14]
rank: i069
created: 2026-11-25T21:02:14Z
updated: 2026-11-26T00:04:41Z
started: 2026-11-25T23:47:55Z
completed: 2026-11-26T00:04:41Z
---

Brief: docs/SPEC.md, Step 2. System prompt built from schema/types.json exactly as the brief gives it. Strict parsing. complexity = (a+b)/200; the type rule with type_hint tie-break and type_agreed.

## Acceptance criteria

- [x] Tests cover the prompt text, parsing edge cases and the combining rules

## Handoff

Prompt, parser, combiner and tests in commit c064acd.
