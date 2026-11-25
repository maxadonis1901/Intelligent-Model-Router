---
id: IMR-25
title: Grid sampler with redistribution
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-22]
rank: i05d
created: 2026-11-25T21:02:13Z
updated: 2026-11-25T23:46:14Z
started: 2026-11-25T23:45:19Z
completed: 2026-11-25T23:46:14Z
---

Brief: docs/SPEC.md, Step 1. 14 types x 5 levels, about 420 per cell, moving the share of an unfillable cell to neighbouring levels of the same type and recording it.

## Acceptance criteria

- [ ] Tests cover sampling and redistribution on fixtures
- [ ] Redistributed cells are written to a report
