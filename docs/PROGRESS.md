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
