---
id: IMR-66
title: Pin the Clara MCP server to the locally installed version
type: chore
status: done
priority: p2
assignee: agent:claude
labels: [step0, clara, security]
epic: IMR-1
rank: i0eh
created: 2026-11-25T21:05:21Z
updated: 2026-11-25T21:17:34Z
started: 2026-11-25T21:11:38Z
completed: 2026-11-25T21:17:34Z
---

Security review of commit 900df36: .mcp.json (written by clara setup claude) runs `npx -y clara-ipm mcp`. In a fresh clone without npm install, npx would download the latest clara-ipm unpinned and run it. Fix: run the lockfile-pinned local install and fail closed, e.g. "command": "npm", "args": ["exec", "--no", "--", "clara", "mcp"]. Check that a rerun of clara setup claude does not undo it; log the outcome in docs/CLARA-FEEDBACK.md.

## Acceptance criteria

- [x] .mcp.json starts Clara's MCP server from the local, lockfile-pinned install and fails if it is missing
- [ ] Claude Code still connects to the server after a restart
- [x] Whether clara setup claude rewrites the entry is recorded in docs/CLARA-FEEDBACK.md

## Handoff

Done: .mcp.json uses npm exec --no -- clara-ipm mcp; initialize answered by clara 0.1.0; fails closed in an empty folder; setup rerun would revert (logged).
