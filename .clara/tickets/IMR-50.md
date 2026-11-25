---
id: IMR-50
title: "Model runtime: ONNX, tokenizer, cache, offline"
type: task
status: todo
priority: p2
labels: [step5, python]
epic: IMR-9
depends_on: [IMR-41]
rank: i0ax
created: 2026-11-25T21:02:21Z
updated: 2026-11-25T21:02:21Z
---

Brief: docs/SPEC.md, Step 5. onnxruntime and a tokenizer, no torch. HF cache, offline mode, pinned revision, local path, variant auto. A tiny stub ONNX graph for tests.

## Acceptance criteria

- [ ] Tests cover cache and offline behaviour with the stub graph
- [ ] Reproduces test-vectors.json with the real model
