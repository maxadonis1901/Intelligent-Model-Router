# Decisions

Each entry: date, decision, why, and whether it departs from the brief (docs/SPEC.md).

## 2026-11-25. Clara docs read from help text and the bundled skill
The brief says to read Clara's `docs/CLI.md` and `docs/MCP.md`. The npm package `clara-ipm@0.1.0`
does not ship a `docs/` folder. I read `clara help <command>` for every command used and the
bundled `plugin/skills/clara/tools.md` (the MCP tool reference). Logged in docs/CLARA-FEEDBACK.md.
Departs from brief: no (the substance, reading the reference before use, is kept).

## 2026-11-25. Clara run from npm, not the local build
Part E overrides B1: `npm install --save-dev clara-ipm`, run with `npx clara --as agent:claude`.
A root `package.json` (private, dev tools only) holds it.

## 2026-11-25. Recommend training on Kaggle, not this Mac (to confirm at Gate 0)
This machine is an M2 Pro with 16 GB of unified memory. A full fine-tune of a 421M-parameter encoder
with AdamW needs about 7 GB for weights, gradients and optimizer state before activations at 512
tokens, on memory shared with macOS, so it would run at a small batch size. The brief's own figure is
about 4 to 5 hours on a Kaggle 2x T4 for about 30,000 questions over 4 epochs; we will have about
54,000 to 60,000 questions, so roughly 8 to 10 hours there, which is close to Kaggle's 12-hour session
limit and means planning for a resume across two sessions. On this Mac I expect it to be several times
slower, over a day of a laptop that must not sleep. Recommendation: dry run and a short pilot on MPS
here, the full run on Kaggle with checkpoints saved to its output. These are estimates; the Laya facts
get verified in IMR-35.

## 2026-11-25. Board shape
- One epic per Part C step (IMR-1, IMR-5 to IMR-12) and one gate ticket per gate (IMR-13 to IMR-19).
- Gate tickets have no dependencies (Part E.5); what each waits for is in its description.
- The first tickets of each step depend on the previous gate ticket, so the board itself enforces the
  gate order: they cannot be claimed until the gate ticket is done.
- Every ticket created with `--status todo` (Part E.4).
- Ticket IMR-47 (package names on PyPI and npm) is placed early in Step 5's epic but only depends on
  Gate 0, so I can check it before Step 5 as the brief asks.
