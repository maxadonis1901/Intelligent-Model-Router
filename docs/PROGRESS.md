# Progress

**State (2026-12-05):** Rework under way after a full review (`docs/DECISIONS.md`, 2026-12-05):
complexity is being made evenly spread, the judge prompt is tested before the paid run, and the
training loop gets warm-up, validation and a "keep the best" copy. Dataset v2 (30,000 prompts, 414
gold) is pushed; v3 adds 4,000. The owner runs the bake-off, labelling, training and the upload
(`docs/RUNBOOK.md`); the agent runs none of them. The router library is paused.

## Steps
- [x] Step 0. Check in (Gate 0 answered in chat)
- [x] Step 1. Build the dataset (v2, 2026-11-28)
- [ ] Step 2. Label with two judges (code done; owner runs `./start_labeling.sh`)
- [ ] Step 3. Train and evaluate (code done; owner runs `./start_training.sh`)
- [ ] Step 4. Publish to Hugging Face (code done; owner runs `./publish_model.sh`; ONNX later)
- [ ] Step 5. The Python library (IMR-47 names checked: free)
- [ ] Step 6. Claude Code integration
- [ ] Step 7. The npm library
- [ ] Step 8. CI/CD, docs and wrap-up

## Rework parts (plan approved 2026-12-05)
- [x] Part 1. Judge prompts v3, v4, v4r side by side; one run folder per version
- [ ] Part 4. Dataset v3 (34,000): coding-agent prompts and short asks, secrets filter first
- [ ] Part 2. Bake-off of the three prompts (`./start_bakeoff.sh`, owner runs it)
- [ ] Part 3. Labels flat by construction; type-disagreed rows teach complexity only
- [ ] Part 5. Training: warm-up, validation each epoch, best copy, `./start_training.sh check`
- [ ] Part 6. Output map so the model's scores are evenly spread
- [ ] Part 7. Evaluation and `docs/MODEL-REPORT.md`
- [ ] Part 8. Docs in line, caps reviewed after a smoke test on the winning prompt

## In flight
Nothing paid. `./start_labeling.sh` refuses to start until the bake-off winner is locked in
`project.json`. No batches, no training runs.

## Rulings (decisions made while carrying out the plan)
Each line: what was decided, why, and what it costs if wrong.
- Part 1. `labelling.prompt_version` starts empty and labelling refuses without it. Why: the paid run
  must not start on a prompt nobody tested. Cost if wrong: none beyond running the bake-off first,
  which is the plan's order.
- Part 1. v4 turns v3's anchor requests into 19 worked examples written as `R,S,K,A,M,overall`, plus
  one short assistant ask. Why: v4 must stay above OpenAI's 1,024-token caching threshold, and the
  bake-off then compares the criteria, not the anchors. Cost if wrong: scores cluster at the example
  values; the bake-off's ties check catches it.
- Part 1. The token bound in the caching test is per version: v3 1,100 to 1,400, v4 and v4r up to
  1,700 (measured 1,528 and 1,565). Cost: about 400 more cached-rate tokens per call.
- Part 1. Claude's reply limits are 24 (v3), 64 (v4), 160 (v4r) tokens. Why: a cut-off reply is billed
  and lost; tokens are billed as used. Cost if wrong: a few cut replies, which the smoke test counts.
- Part 1. A run record written before versions existed counts as v3 (the only prompt there was).
- Part 1. `FakeJudge` defaults to v3. Why: every older test keeps its numbers. Cost: none.
- Part 1. Cached token counts do not claim a run folder; each is stored under a hash of the model and
  the system prompt, so one version's counts are never used for another. Why: a run refused by the
  spend cap must leave no run record (an existing test). Cost: none.
- Whole plan. No separate worktree: the approved plan says to commit and push each part to `main`.
