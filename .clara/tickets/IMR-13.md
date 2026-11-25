---
id: IMR-13
title: "Gate 0: Ready to start"
type: task
status: blocked
priority: p0
assignee: agent:claude
labels: [gate]
epic: IMR-1
rank: i02p
blocked_reason: Step 0 is done. Four answers and some person-only Clara commands are needed before Step 1.
blocked_question: "1) GitHub remote to push to, or 'none for now'? 2) Labelling spend cap (default 80 USD)? 3) Train on this Mac (M2 Pro, 16 GB) or on Kaggle? Recommended: Kaggle for the full run, MPS here for the dry run and a pilot. 4) Please run: npx clara idea --from docs/IDEA.md; npx clara config review.mode gates; npx clara config checks '[{\"name\":\"checks\",\"run\":\"sh scripts/check.sh\"}]'; npx clara trust then npx clara trust --yes; npx clara approve IMR-2, IMR-3 and IMR-4."
created: 2026-11-25T21:02:09Z
updated: 2026-11-25T21:03:40Z
started: 2026-11-25T21:03:40Z
---

Waits for: all Step 0 tickets. Ask: GitHub remote, spend cap, where to train, and for the person to run clara idea, clara config (review mode and checks) and clara trust. Approve Step 0 tickets in review.

## Acceptance criteria

- [ ] The person has answered the four questions
- [ ] review.mode is gates and checks are set and trusted
