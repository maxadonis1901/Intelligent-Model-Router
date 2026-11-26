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

## 2026-11-25. Gate 0 answers (given in chat, quoted on IMR-13)
- GitHub remote: https://github.com/sherwinvishesh/Intelligent-Model-Router (private, was empty). Added as
  `origin`; pushing is allowed from here on.
- Training: on this laptop (M2 Pro, 16 GB, MPS), not Kaggle. This overrides my recommendation. Training
  code will be built for MPS with small batches, gradient accumulation, frequent checkpoints and resume,
  and the run will need the Mac kept awake (`caffeinate`).
- Model and dataset go to Hugging Face later (Gate 5, as planned).
- Spend cap: not answered, so the default `LABEL_BUDGET_USD=80` stands until changed.
- "Complete the 3 in review": approving is a person-only Clara action (Part E.3), so I asked the person
  to run `clara approve` rather than do it as them.

## 2026-11-25. Removed the Gate 0 dependency from IMR-20, IMR-47 and IMR-55
The gate was answered in chat, but the ticket stays blocked until the person runs `clara answer`.
So Step 1 does not stall, I replaced `depends_on IMR-13` with `relates IMR-13` on the three tickets that
waited on it. Later gates keep their dependencies.

## 2026-11-25: Labelling and training code written before Gates 1 and 3
The person asked (in chat) for the batch labelling and training code to be written now, alongside
the dataset. IMR-28 and IMR-29 no longer depend on Gate 1 (IMR-14), and IMR-35 no longer depends on
Gate 3 (IMR-16); each now `relates` to its gate. Only code and free checks happen early: no paid
call, no smoke test, no full run and no training run starts before the gate that covers it.

## 2026-11-25: Synthetic fill and short agent prompts
- A short cell is topped up first by same-level template prompts (within the type's 30% cap), then
  by real prompts from the nearest levels. This keeps the levels even for a thin type; every move
  is recorded in the build report.
- The 600 short agent prompts are hand-written for this project, so they are marked
  `synthetic: true`. They sit outside the grid and its 30% cap. Variants of one phrasing share a
  group and always land in the same split.

## 2026-11-25: Stack Exchange via the HuggingFaceTB/stackexchange_2025_md mirror
The official dump now needs a logged-in click-through ("I do not intend to use the file for LLM
training"). We read the ungated Hugging Face mirror of the 2024-12-31 dump instead, column by
column, so only the rows we keep are downloaded. Content is CC BY-SA, so every row keeps the
question URL, the author's name and profile link, and the Stack Exchange part of the published
dataset must be CC BY-SA 4.0. To raise at Gate 1: whether the click-through's intent matters for
a router model (which is not a generative LLM) and the share-alike effect on the dataset licence.

## 2026-11-25: How labels map onto Laya (IMR-35)
Facts in `docs/VERIFIED.md` (Laya section). Laya 0.5.4 takes soft targets for both question kinds, so:
- **Complexity** is a `score` question with five levels, one per rubric band (trivial … expert). Each
  judge's 0–100 value maps to the level scale (`value / 100 × 4`) and is split linearly between its
  two neighbouring levels; the two judges get half the mass each. The expected level over this target
  is exactly the averaged label × 4, so the spec's `complexity` is preserved and disagreement is kept.
  Inference: `score = expected level / 4`.
- **Type** is a `choice` over the 15 names. Resolved rows train one-hot; unresolved rows
  (`type_agreed: false`) train 50/50 over the two judges' types, the spec's split target.
- **Truncation:** Laya keeps only the start of a long prompt. We cut to start + end ourselves (one
  shared function, also used at inference) so Laya's own cut never fires.
- **Base revision:** pinned to Laya's reviewed SHA `55cf4c4e…` of `convaiinnovations/laya`
  (Apache-2.0), downloaded into the cache and passed to `laya-train --base` as a path.
- **Resume and export:** `laya-train` saves weights per epoch but cannot resume, and Laya ships no
  ONNX exporter. IMR-38 writes a driver that saves optimizer state, and the npm/Python ONNX path needs
  our own exporter (to raise if it turns out larger than a ticket).

## 2026-11-25: The owner runs labelling and training with two scripts

The owner asked to start labelling and training themselves, not have the agent run them. So:
- `./start_labeling.sh` checks the venv, the two key names in `.env` (values never printed) and the
  built dataset, runs the 100-prompt smoke test, prints the full-run estimate from real token counts,
  and asks before each step that spends money. Answering yes at the prompt is the Gate 2 approval.
  Then `python -m imr_training.labelling run --yes` submits, collects every 5 minutes, retries
  unusable replies once and builds `artifacts/labels/labels.jsonl`. The spend cap still applies in code.
- `./start_training.sh` refuses to start while any label is pending, then runs the baselines, writes
  the Laya data and fine-tunes with `imr_training.model.train` (gradient checkpointing on, micro-batch
  4 x 16 accumulation, so 64 prompts per update, to fit 16 GB). Both scripts are safe to stop and rerun.
- The agent never starts either one.
