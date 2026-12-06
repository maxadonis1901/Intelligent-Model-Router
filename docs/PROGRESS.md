# Progress

**State (2026-12-05):** Rework under way after a full review (`docs/DECISIONS.md`, 2026-12-05):
complexity is being made evenly spread, the judge prompt is tested before the paid run, and the
training loop gets warm-up, validation and a "keep the best" copy. Dataset v3 (33,000 prompts, 414
gold) is pushed: the 30,000 of v2 unchanged, plus 1,000 short asks and 2,000 coding-agent prompts. The owner runs the bake-off, labelling, training and the upload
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
- [x] Part 4. Dataset v3 (33,000): coding-agent prompts and short asks, secrets filter first
- [x] Part 2. Bake-off of the three prompts: code done; the owner runs `./start_bakeoff.sh`
- [x] Part 3. Labels flat by construction; type-disagreed rows teach complexity only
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
- Part 4. The coding-agent pool is 2,000 rows, not the plan's 3,000 (total 33,000, not 34,000). Why:
  open, MIT-licensed session exports gave 2,204 clean candidates under the caps below. Cost if wrong:
  fewer real agent prompts than planned; a further pool can be added later without moving a row.
- Part 4. The pool comes from DataClaw exports (21 repositories, 18 owners, each pinned to a commit),
  not SWE-chat. Why: SWE-chat is gated and no read token is set; a mirror must not be used to get
  round a gate. Cost: two owners hold 54% of the pool (27% each), and many sessions are Gemini CLI,
  Codex or OpenCode, not only Claude Code. SWE-chat can be added as one more pool.
- Part 4. Caps: 3 prompts per session, 120 per project, 600 per owner, 100 plan hand-offs (7 seen).
  The largest export is read every third day file. Why: no single person or project should set what
  "a coding-agent prompt" looks like. Cost: the owner share above is the best these exports allow.
- Part 4. Dropped as not typed by a person: tool-written turns, sessions on a Haiku model (subagents
  and warm-ups), `openclaw` and `cursor` sessions (bots and briefs an agent wrote), turns over 6,000
  characters, turns with an image marker or `[REDACTED]`. Gemini CLI sessions are kept. Cost: a
  subagent on the main model can slip in; a typed prompt that opens with pasted markup is lost; a
  turn somebody pasted from another model's answer is kept, because it is what the agent received.
- Part 4. Copies of another owner's sessions and one unreadable export are never used; each is listed
  with its reason in `data/SOURCES.md`. `risenlab/agentlogs` is not used: collected without opt-in.
- Part 4. The secrets filter (keys, tokens, private-key blocks, passwords in URLs, home-folder paths)
  runs only on sources that ask for it (`scan_secrets`), before the pick. A matching prompt is
  dropped, never edited. Why: on the 30,000 older rows it matches 273, nearly all example paths and
  sample keys from public benchmarks; dropping them would change dataset v2. Cost: none known. The
  built pool has no match.
- Part 4. Cleaning and duplicate removal come before the pick of three per session. Why: otherwise a
  session of mostly unusable turns gives nothing.
- Part 4. Short asks: 1,000 CLINC150 utterances as typed, at most 30 candidates per intent,
  out-of-scope left out, never an utterance the grid already uses.
- Part 4. Pool rows carry placeholder hints (`conversation`/`L1`, `agent_tool_use`/`L3`). Nothing
  trains on a hint, and the smoke sample keeps to grid rows. Cost if a reader takes them as labels.
- Part 4. Each pool is picked and split with its own seeded generators and loses every duplicate to
  an earlier row; validation and test take 5% of each part. Proven on the build: all 30,000 earlier
  rows and the 414 gold rows are the same apart from the new `pool` field, in the same order.
- Part 4. Licence dates are per source. Every Hub dataset card was read again on 2026-12-05 and none
  had changed; the two pool sources were checked that day. Nine sources name no licence on their
  card (SWE-bench x2, NL2Bash, MuSiQue, FOLIO, LSAT-LR, Mind2Web, MedQuAD, Natural Questions) and
  the Stack Exchange sites are not Hub datasets: those rest on the 2026-11-25 check of the upstream
  repository. Cost if wrong: a source would have to be pulled and the build repeated.
- Part 4. `docs/DATASET-REPORT.md` prints three sample prompts per pool, so real coding-agent prompts
  appear there. They are MIT-licensed, self-published and passed the secrets filter.
- Part 1 (after the security review). One budget covers every run folder under the same parent, so
  the folders of v3, v4 and v4r spend from a single total cap and a single cap per judge (`Ledger` in
  `labelling/pipeline.py`). Why: with one folder per version, three versions could each have spent
  up to the cap. Cost if wrong: a labelling run counts the smoke test of another version against its
  cap and stops a few cents early; `status` names the folders it counted (`budget_covers`).
- Part 2. Real difficulty of an exam question = the mean share of the 112 models that got it wrong.
  A repeated row counts once and a contradicted one as half right; a question seen in a benchmark
  format we leave out is dropped; GPQA questions that start with the same 200 characters are one
  question; GSM8K is cut to its last question. The results file is pinned to one commit and a
  missing file is an error. Cost if wrong: a slightly different sample, never a silent empty check.
- Part 2. An issue's prompt is "Fix this issue in the repository X." plus the issue, cut like a
  dataset prompt; unrated issues are left out. Only 3 of the 150 sampled issues are rated over 4
  hours (the set holds few), so the top of that scale rests on little.
- Part 2. The sample is 600 prompts: 150 of ours (115 grid over the types, 15 short asks, 20
  coding-agent prompts), 300 exam questions (60 per benchmark), 150 issues; one in six is asked
  twice. Drawn once with a fixed seed and saved; a short source stops the draw. Checked: two draws
  are identical.
- Part 2. Step-1 numbers are read on our own 150 prompts, and the worse judge decides unreadable
  replies and the fullest band. An unreadable first reply is a prompt in the judge's retries file,
  counted over both askings. A version dropped at step 1 is left out of the difficulty comparison,
  so the others are compared on every prompt they all labelled.
- Part 2. "Clearly better" is a paired bootstrap (2,000 resamples, fixed seed, inside each
  benchmark, every scorer on the same resamples) and a smallest gap of 0.03 in rank correlation.
  Why the smallest gap: on the real sample with fake judges, a steady gap of 0.003 dropped two
  versions. Cost if wrong: a real gap under 0.03 is ignored, which changes nothing in use.
- Part 2. The exam score is the middle value of the five per-benchmark correlations; a correlation
  that cannot be computed counts as 0.
- Part 2. The bake-off has its own ceiling (`BAKEOFF_BUDGET_USD`, default 25) inside the shared
  caps, and the estimate of all six runs is checked before the first batch. Its run folders sit
  beside the labelling ones, so one ledger covers them all. Cost: a submit-time stop during a run
  names `LABEL_BUDGET_USD` even when the bake-off ceiling is the cap that binds.
- Part 2. The report never copies benchmark text; its examples are our own prompts. A bake-off made
  with fake judges can never lock the real prompt, and code never swaps a locked version: a
  different winner later is refused until a person edits `project.json`.
- Part 2. `start_bakeoff.sh` asks three times (start, lock, commit and push); `-y` answers yes. On
  NO-GO it locks nothing and exits 0. It commits only the report and `project.json`.
- Part 2. Exit codes of the bake-off CLI: 0 done (GO or NO-GO), 1 refused, 3 to 7 the clean stops
  shared with labelling, 10 not finished yet.
- Part 2. `.env` is loaded in one place (`shared.load_env`) and no test may load it
  (`tests/conftest.py`). Every Hub read is anonymous (`token=False`) unless inside
  `hub.signed_in`. Why: a token in the environment was sent with public reads although the code
  said otherwise. Cost: none; no source needs a token today.
- Part 2. The run loop moved to `labelling/run.py`, the clean stops to `labelling/failures.py`, the
  judge factory to `judge.py`; runs waited for together print the shared spend once per pass.
- Fact, not a ruling. The grid is balanced by type, not by level: its 26,499 training rows fill 104
  of the 115 type-by-level cells (levels hold 2,748 to 7,262 rows). The flat guarantee does not
  depend on equal cells, because the score is a position in the order.
- Part 3. A judge's ordering key is `overall * 21 + sum(criteria)`: one overall point outweighs all
  five criteria together, so the criteria only break ties. Places are counted in half-ranks (ties
  share the middle), rounded to 6 decimals. Two steps: each judge's place, then the place of the sum.
- Part 3. The scale is fitted on the grid prompts of the training split that both judges answered;
  validation, test, gold and the other pools are placed on it. Nothing about the scale is saved: it
  is fitted again from `dataset/labels.jsonl` whenever needed. Cost if wrong: none; the fit is fixed
  by the file.
- Part 3. `combine` writes `raw_complexity` (the plain mean) instead of `complexity`; finalize adds
  `flat_a`, `flat_b` and `complexity`. The judges' own fields are never changed. A labels file
  without the flat fields is refused by training and evaluation with a pointer to
  `./finish_labeling.sh`.
- Part 3. Rows whose judges gave different types teach complexity only (no type target). This
  replaces the 2026-11-27 rule that skipped them; the owner approved it with the plan. Cost if wrong:
  complexity is learnt from prompts whose type is unclear, which the type head never sees.
- Part 3. The complexity target is centred on the flat score c: half the mass at c - w and half at
  c + w, w = half the gap between the judges' places, kept inside 0 to 1. Its expected level is
  always c. Cost if wrong: a wider target than needed for prompts the judges split on.
- Part 3. The spread verdict is PASS only when both the training grid (which fixes the scale) and,
  apart, the grid of validation and test (only placed on it) hold 15% to 25% in every band. A FAIL is
  never pushed by `./finish_labeling.sh`. Finalize stops with exit 10 when no training grid prompt
  has two answers.
- Part 3. A fake finalize writes its labels and report beside the fake run, never into `dataset/` or
  `docs/`. Found while testing: before this a fake finalize overwrote the real files.
- Part 3. Krippendorff's alpha in the label report is on the raw overall scores (how alike the
  numbers are); the rank correlation covers the order. Repeatability is measured by the bake-off and
  the report points there, because labelling asks each prompt once.
- Part 3. The report's example prompts skip any that the secrets filter matches.
- Part 3. The measures shared by the bake-off and the label report moved to `labelling/measures.py`,
  the Markdown pieces of every report to `imr_training/pages.py`.
