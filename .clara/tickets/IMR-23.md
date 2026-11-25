---
id: IMR-23
title: Source fetchers with a per-source cache
type: task
status: todo
priority: p2
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-21, IMR-22]
rank: i04x
created: 2026-11-25T21:02:12Z
updated: 2026-11-25T21:02:12Z
---

Brief: docs/SPEC.md, Step 1. One fetcher per source, each writing its own cached file with type_hint, level_hint and attribution (Stack Exchange: question id, URL, author). A rerun skips sources already done.

## Acceptance criteria

- [ ] Every source in data/SOURCES.md has a fetcher
- [ ] A rerun skips finished sources
- [ ] Records carry type_hint, level_hint, source, source_id, source_url, licence
