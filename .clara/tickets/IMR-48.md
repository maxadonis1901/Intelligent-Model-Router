---
id: IMR-48
title: Config schema, validation, layering and presets
type: task
status: in_progress
priority: p2
assignee: agent:claude
labels: [step5, python]
epic: IMR-9
depends_on: [IMR-20]
rank: i0ah
created: 2026-11-25T21:02:20Z
updated: 2026-11-26T01:02:55Z
started: 2026-11-26T00:54:51Z
---

Brief: docs/SPEC.md, Step 5. schema/config.schema.json shared by both libraries. Clear errors for gaps in ranges. Layering: defaults, user, project, env, flags. Presets: balanced, save money, best quality.

## Acceptance criteria

- [ ] Tests cover validation errors, layering and presets

## Handoff

Security fix required before completing: a project config (.intelligent-model-router.json, found by walking up from cwd) is untrusted input from cloned repos, yet it may set command/target (command execution on run) and model_source (what model loads). Plan: honour command, target and model_source only from user config, env and flags (reject them in the project layer with a clear error), or add an explicit per-file trust record in the user config dir; stop the upward search at the git root or HOME. Add tests for both.
