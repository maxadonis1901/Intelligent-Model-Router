---
id: IMR-23
title: Source fetchers with a per-source cache
type: task
status: done
priority: p2
assignee: agent:claude
labels: [step1, dataset]
epic: IMR-5
depends_on: [IMR-21, IMR-22]
rank: i04x
created: 2026-11-25T21:02:12Z
updated: 2026-11-26T00:30:12Z
started: 2026-11-26T00:28:49Z
completed: 2026-11-26T00:30:12Z
---

Brief: docs/SPEC.md, Step 1. One fetcher per source, each writing its own cached file with type_hint, level_hint and attribution (Stack Exchange: question id, URL, author). A rerun skips sources already done.

## Acceptance criteria

- [x] Every source in data/SOURCES.md has a fetcher
- [x] A rerun skips finished sources
- [x] Records carry type_hint, level_hint, source, source_id, source_url, licence

## Handoff

Every registry source has a fetch function (hf_sources / se_sources); fetch.py caches per source in data/raw with a .done.json marker and version; tests cover rerun skip and version bump.
