# Progress

**State (2026-12-05):** The rework after the full review (`docs/DECISIONS.md`, 2026-12-05) is code
complete. Complexity is evenly spread by construction, in the labels and in the model's output; the
judge prompt is chosen by a bake-off before the paid run; training has warm-up, a validation check each
epoch and a "keep the best" copy; `docs/MODEL-REPORT.md` judges the model against real difficulty.
Dataset v3 (33,000 prompts, 414 gold) is pushed. The owner runs the bake-off, labelling, training and
the upload (`docs/RUNBOOK.md`); the agent runs none of them. The libraries come after the model; their
idea and the competition are in `docs/LIBRARY-IDEA.md`.

## Steps
- [x] Step 0. Check in (Gate 0 answered in chat)
- [x] Step 1. Build the dataset (v2, 2026-11-28)
- [x] Step 2. Label with two judges (2026-12-06: 33,358 of 33,414 answered, spread PASS, $76.20;
  dataset private on Hugging Face)
- [x] Step 3. Train and evaluate (run-1 on the M4 Max; `docs/MODEL-REPORT.md`)
- [x] Step 4. Publish to Hugging Face (private until the library ships; card fixed from this laptop)
- [ ] Step 5. The Python library (IMR-47 names checked: free); the plan is kept locally by the owner
- [ ] Step 6. Claude Code integration (the proxy, launcher, plugin; same plan)
- [~] Step 7. The npm library: dropped by the owner on 2026-12-07 (`docs/DECISIONS.md`)
- [ ] Step 8. CI/CD, docs and wrap-up

## Rework parts (plan approved 2026-12-05)
- [x] Part 1. Judge prompts v3, v4, v4r side by side; one run folder per version
- [x] Part 4. Dataset v3 (33,000): coding-agent prompts and short asks, secrets filter first
- [x] Part 2. Bake-off of the three prompts: code done; `./start_bakeoff.sh`
- [x] Part 3. Labels flat by construction; type-disagreed rows teach complexity only
- [x] Part 5. Training: warm-up, validation each epoch, best copy, `./start_training.sh check`
- [x] Part 6. Output map so the model's scores are evenly spread
- [x] Part 7. Evaluation and `docs/MODEL-REPORT.md`
- [x] Part 8. Docs in line
- [x] Two labelling commands: `./test_labeling.sh`, then `./start_labeling.sh` (owner's request)
- [x] One question at a time through the normal API, saved every 25; three scripts: bake-off,
  labelling, finalize (owner's request)

## In flight
The model (run-1) is on Hugging Face, private, with its card. The pip library is being built phase by
phase (the plan is kept locally).
- Phase 0 (checks): done; findings in `docs/DECISIONS.md`.
- Phase 1 (engine): done. `intelligent_model_router.engine` downloads the model once at a pinned
  revision (or reads a local folder), falls back to the cache when offline, and explains a private model,
  a missing token or an offline miss in plain words. Cutting, output map and bands are the training ones;
  200 test vectors from the training `Predictor` match on the Mac GPU and on CPU (same type unless the
  model rates two types equal, complexity within 0.01). `IMR_ENGINE=fake` gives a stand-in engine, so
  tests and CI never download. The default `model_source.revision` is now `pinned`, not `main`.
- Phase 2 (config and decisions): done. Four profiles (`data/profiles.json`) with tiers as shares;
  per-type "always", "at least", "at most" or own tiers; rules; fallbacks (Fable to Opus by default);
  a model list with ids, prices, context sizes and effort (`data/models.json`). `policy.Policy` makes
  each decision with a one-line reason; complexity confidence is kept (numbers in `docs/DECISIONS.md`).
  Settings are saved to the user or project file only after the whole config checks out.
- Phase 3 (the Python API): done. `Router` and `Route` (`router.py`), conversations (`session.py`:
  follow-ups keep the task's level, a step down waits until the cache maths says it pays, pin, clear),
  and the decision log (`log.py`, off by default, no prompt text unless asked). `model_source.device`
  replaces `variant`.
- Phase 4 (the proxy for Claude Code): done. `python -m intelligent_model_router.proxy` listens on
  127.0.0.1:4747; Claude Code runs with `ANTHROPIC_BASE_URL` set to it. Each typed prompt is routed, the
  rest of its task keeps the model, background calls, subagents and other paths pass on unchanged.
  Fallback before streaming (Fable to Opus), fail open, on/off/pin through a control file, a status
  file, settings reload. Tested against a fake API (no paid call). The owner's check with the real
  Claude Code: `./test_proxy.sh` (`docs/RUNBOOK.md`, step 8).
- Phase 5 (setup and the command line): done. `imr setup` (profile, mode, download, a five-prompt
  test, status line and alias only with consent), `imr claude`, `imr doctor`, `imr status`, `on`, `off`,
  `pin`, `unpin`, `run`, `route`, `score`, `test`, `why`, `report`, the settings commands, `proxy
  start/stop/restart`, `serve`, `download`, `statusline`, `uninstall-hooks`. Fixed exit codes. A shadow
  mode that only logs what routing would do. 62 tests drive the command end to end with a fake model
  and a fake `claude`.
- Phase 6 (the settings page): done. `imr settings` opens a page in the browser for your settings or
  this project's: choose a profile, drag the lines between models (or move them with the arrow keys)
  and see where sample prompts land and what a mix of prompts would cost, set prompt types, rules for
  words and fallbacks, and try any prompt. Nothing is written until Review and save; a file changed by
  hand meanwhile is never overwritten; Undo after saving. Served on 127.0.0.1 behind a random token.
  Driven in headless Chromium in both themes and on a phone-sized window (`tests/test_ui_browser.py`).
- Phase 7 (the Claude Code plugin): done. `imr mcp` is an MCP server on stdio with six tools
  (`score_prompt`, `route_prompt`, `get_config`, `use_profile`, `set_tiers`, `set_type_model`); the
  plugin in `integrations/claude-code/` adds it, the `routing-settings` skill and three subagents
  (Haiku, Sonnet, Opus); `imr plugin install` adds it to the project (`--local`, `--user`). A test
  starts the real Claude Code with the plugin in a temporary project, against a stand-in for the API
  on 127.0.0.1, and calls each tool and the Haiku subagent once; nothing is billed.
- Phase 8 (the proxy for tools that speak the OpenAI API): done. The proxy answers at
  `http://127.0.0.1:4747/openai/v1`; a tool asks for the model `imr` and each prompt is routed with the
  same settings as Claude Code. `imr openai models haiku=… sonnet=… opus=…` names the ids (with an
  optional reasoning effort), `imr openai run <tool>` or `eval "$(imr openai env)"` points a tool at it,
  `imr openai upstream` for another API, `imr doctor` checks it. Chat Completions and Responses, streamed
  or not, fallback before the reply starts; tested against a fake OpenAI API (no paid call). How to use
  it: `docs/OTHER-TOOLS.md`.
- Phase 9 (docs, CI, packaging): done. `README.md` with the two-command start and the honest results;
  `docs/CONFIG.md`, `CLI.md`, `CLAUDE-CODE.md`, `TYPES.md`, `OTHER-TOOLS.md`, `ROADMAP.md`;
  `CONTRIBUTING.md`, `SECURITY.md`, `LICENSE` (Apache-2.0 since 2026-12-07, MIT before). The reference parts of the docs and the PyPI
  readme are written from the code by `scripts/gen_docs.py`; tests fail when they are stale or a link
  leads nowhere. CI (`.github/workflows/ci.yml`): lint, the tests on Linux, macOS and Windows with
  Python 3.11 to 3.13 (the stand-in engine, no download), a clean install of the built wheel, and a
  hand-run job for the real model. `release.yml` publishes to PyPI with trusted publishing, off until
  `PYPI_PUBLISH` is set. Version 0.1.0.
- The website (`website/`): one static page with self-hosted fonts and a strict CSP; every number on it
  is from `imr route`, the shipped profiles or `docs/MODEL-REPORT.md`. `.github/workflows/pages.yml`
  deploys it once Pages is on with GitHub Actions as its source; until then it only checks it
  (`scripts/check_site.py`, also in `scripts/check.sh`). README and Hugging Face card rewritten with a
  banner, headline figures and the profiles; the card goes live when `./publish_model.sh` is rerun.
- Codex and Antigravity (2026-12-22): done in code and tests, against stand-ins. `imr codex`, `imr antigravity`,
  `imr connect`, the proxy's ChatGPT and Gemini sides, shipped GPT and Gemini levels, and
  `docs/CODEX-ANTIGRAVITY.md`. Left: a run with the real Codex and the real Antigravity, then a release.
- Next: Phase 10 (release), the owner's steps in `docs/RUNBOOK.md` section 10.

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
- Part 2. `start_bakeoff.sh` asked three times (start, lock, commit and push). Superseded by the
  two labelling commands below: no questions, NO-GO is exit 11.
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
  `./start_labeling.sh`.
- Part 3. Rows whose judges gave different types teach complexity only (no type target). This
  replaces the 2026-11-27 rule that skipped them; the owner approved it with the plan. Cost if wrong:
  complexity is learnt from prompts whose type is unclear, which the type head never sees.
- Part 3. The complexity target is centred on the flat score c: half the mass at c - w and half at
  c + w, w = half the gap between the judges' places, kept inside 0 to 1. Its expected level is
  always c. Cost if wrong: a wider target than needed for prompts the judges split on.
- Part 3. The spread verdict is PASS only when both the training grid (which fixes the scale) and,
  apart, the grid of validation and test (only placed on it) hold 15% to 25% in every band. A FAIL is
  never pushed by `./start_labeling.sh`. Finalize stops with exit 10 when no training grid prompt
  has two answers.
- Part 3. A fake finalize writes its labels and report beside the fake run, never into `dataset/` or
  `docs/`. Found while testing: before this a fake finalize overwrote the real files.
- Part 3. Krippendorff's alpha in the label report is on the raw overall scores (how alike the
  numbers are); the rank correlation covers the order. Repeatability is measured by the bake-off and
  the report points there, because labelling asks each prompt once.
- Part 3. The report's example prompts skip any that the secrets filter matches.
- Part 3. The measures shared by the bake-off and the label report moved to `labelling/measures.py`,
  the Markdown pieces of every report to `imr_training/pages.py`.
- Part 5. The warm-up is 5% of all updates (at least one), then half a cosine to 1e-6, one LambdaLR
  over both parameter groups. Why: its saved state is plain numbers and loads with
  `weights_only=True`. Cost if wrong: a shorter or longer warm-up than ideal; 5% is the common choice.
- Part 5. The epoch's validation score is the mean of the complexity rank correlation and the type
  accuracy (on agreed rows); the best score picks the final model. The check saves and restores the
  CPU, GPU, Python and shuffle random states and switches back to training mode, so a run with checks
  trains exactly as one without (tested). Cost if wrong: an epoch picked on a blend the owner would
  weigh differently; every epoch's score is in `train_report.json`.
- Part 5. A run is known by its settings and the sha256 of the data, the validation file and every
  file of the base model, not their paths. Why: a moved folder must resume. Cost if wrong: hashing
  the 1.6 GB base model adds a few seconds at start.
- Part 5. The check trains 200 prompts for 4 epochs (about 28 updates, not exactly 30) with 200
  validation prompts, stops at 14, resumes in a new process, loads the model with `laya.load`, asks
  it three prompts and scores 100 test prompts. The pass stamp holds a hash of the machine (never
  its name) and the batch settings; another machine or other settings need their own check.
- Part 5. The speed printed and stamped leaves the validation time out; the expected run time says
  "plus the checks". Cost if wrong: the finish time printed is early by the time of three checks.
- Part 6. The output map has 21 points (0%, 5%, ... 100% of the balanced validation prompts' raw
  scores), straight lines between them, tied points pulled apart by 1e-6 so it strictly rises. It
  needs at least 42 prompts and refuses fewer. Why: few points cannot bend the curve wrongly on a
  small validation set. Cost if wrong: a slightly coarser stretch than a finer map would give.
- Part 6. The predictor refuses a model folder without `output_map.json`, and `publish.py` refuses
  to upload one. Why: a model without its map answers bunched scores while looking fine. Cost if
  wrong: none; the map is written at the end of every training run.
- Part 6. The type confidence is Laya's calibrated top-choice probability (`answer_confidence`),
  not the entropy figure. Each answer also says `cut: true` when the prompt was longer than the
  model reads and only its start and end were seen.
- Part 7. Complexity is evaluated on every answered test row, the type on rows where both judges
  agreed, in `eval/model.py`, `eval/baselines.py` and the model report alike: the same rule as
  training.
- Part 7. The model report judges the spread on the balanced (grid) test prompts only, which the map
  never saw; no grid prompt is a FAIL. Short asks and the other pools get their own rows and are
  free to sit low or high.
- Part 7. Real difficulty uses EmbedLLM's test questions (the bake-off used val). A question counts
  as one we trained on when half its runs of eight words appear in `dataset/questions.jsonl`, or,
  under eight words, when it appears whole: 79 of 1,785 are dropped (69 MMLU, 7 MedMCQA, 3 GSM8K),
  1,706 kept. The verdict is the bake-off's paired bootstrap against prompt length and random
  scores on the per-benchmark middle value. Cost if wrong: a near-copy that differs in most
  eight-word runs stays in and flatters the model a little.
- Part 7. In the routing curve, ties in score are broken by a fixed random draw, not by file order,
  which would favour whichever benchmark comes first.
- Part 7. `start_training.sh` writes `docs/MODEL-REPORT.md` and, only at a terminal, asks before it
  commits and pushes that one file.
- Final review. A Claude batch lost in a crash is never matched to a batch id that this run folder
  or one beside it (bake-off, other versions) already recorded. Why: two folders share one account,
  and taking another folder's batch would pay for it twice or mix labels. Cost if wrong: none.
- Final review. Paid commands use the locked prompt version only; `--prompt-version` names another
  for fake runs and free commands (exit 8 otherwise). Why: a typo must not buy 33,000 labels with an
  untested prompt. Cost if wrong: one more edit of `project.json` to try another version for real.
- Final review. The bake-off's NO-GO is exit 11, and `start_labeling.sh` reads only 11 as NO-GO; any
  other failure prints its message and stops. Why: a crash read as "NO-GO" would hide the real error.
- Final review. An old smoke test is moved aside, never deleted: the caps count what it cost.
- Two commands. `ping` is not counted against the caps (well under a cent) and works before a lock,
  sending v4 then. Why: the readiness test must run before the bake-off. Cost if wrong: a few cents
  missing from the ledger after many reruns.
- Two commands. A provider that does not answer is retried 12 passes in a row (about an hour at 5
  minutes), then exit 4; the count resets after a pass that works. Why: an internet drop at night
  should not end a day-long run. Safe because each pass looks up a batch whose creation was cut off
  before sending again. Cost if wrong: a stop comes an hour later than it could.
- Two commands. Results and batch listings are read in full inside the error mapping, so a drop half
  way is a retry, not a traceback. Cost: a results file is held in memory (2,000 replies).
- Two commands. 401, 403 and 404 from a provider are exit 12 (AccessRefused), naming the key and the
  model. Why: before, they were a traceback. Cost if wrong: a 404 for a batch id that vanished reads
  as "fix the key"; the message says to check with `./test_labeling.sh`, which would pass.
- Two commands. `start_labeling.sh` commits the labels, both reports and `project.json` with
  `git commit -- <files>`, so nothing else staged is swept in; a failed push leaves the commit and
  says to push later. The smoke test's spread warnings no longer stop anything: finalize checks the
  spread itself. A spread FAIL and a NO-GO still stop, and rerunning gives the same answer.
- Last check of the judge prompts. v4 and v4r add one type rule: a question about the person's own
  calendar, tasks, messages or files is agent_tool_use. Why: "what are my upcoming tasks" fitted
  three types, and a row the judges split teaches no type. v3 is unchanged (pinned to the byte).
  Cost if wrong: such asks lean to agent_tool_use; their complexity is not affected.
- Two commands. The caps per the owner ("forget about the money"): `LABEL_BUDGET_USD` 300 as a guard,
  no OpenAI default (exit 6 stops an empty account), the bake-off keeps 25. Superseded below.
- No caps (owner, 2026-12-05). Every spend cap, estimate and token count is removed; earlier rulings
  here about the caps, `Ledger` and `budget_covers` no longer apply. Spend is reported per judge
  from reported usage only. Old manifest entries may still carry `estimate_usd`; it is ignored, so
  the 12 bake-off batches already sent are collected by the next run. Ctrl-C is exit 130 with a
  message instead of a traceback. Cost if wrong: a bug that loops on sending would not be stopped by
  a cap; the guards against sending a prompt twice (manifest, in-flight check, `find_batch`) stand.

- One question at a time (owner, 2026-12-05). The batch code, the smoke test and exit codes 5 and 7
  are removed; earlier rulings here about batches, `find_batch`, adoption after a crash and the smoke
  folder no longer apply. The guard against paying twice is now the reply files: a question with a
  usable answer, or two unusable ones, is never asked again. A manifest from before prompt versions is
  no longer read as v3 (no such folder is left). Cost if wrong: a power cut loses at most the last 24
  questions' answers, which are asked and paid again.
- Library Phase 2. A rule's "at least" or "at most" is applied after the type's, so it wins. Why: a
  rule is the user's own explicit word about matching text; a type is the model's guess. Cost if
  wrong: a user who wants the type to win must use "always" on the type or narrow the rule.
- Library Phase 2. Unsure moves one tier up within the tiers in use (a type's own tiers if it has
  them), not one step up the whole model list. Why: the tiers are what the user chose to pay for.
  Cost if wrong: an unsure prompt in a two-tier setup can jump further than one model.
- Library Phase 2. A request too big for the chosen model goes to the next stronger model that fits,
  else the strongest weaker one; this wins over "at most". Why: a request that does not fit always
  fails. Cost if wrong: a capped type can reach a dearer model on a huge request.
- Library Phase 2. With no score (the engine failed to load), the default model is used and rules
  still apply. Why: the proxy must never stop the user's work. Cost if wrong: none; the reason says so.
- Library Phase 3. `router.py` (the decision maker) was renamed `policy.py`, and `router.py` is now the
  user-facing API. Why: people import `Router` from `router`; the plan names it so. Cost: none, nothing
  was released.
- Library Phase 3. A step down is charged a "return ticket": writing the current model's cache again
  for the whole conversation. Why: without it, a conversation that alternates easy and hard prompts
  rewrites the dear model's cache each time. Cost if wrong: a long conversation stays on the stronger
  model through a run of easy prompts it could have moved down for; `step_down: "always"` turns it off.
- Library Phase 3. The workload estimate (6 requests, 2,000 new and 600 output tokens each) is a guess
  for a coding agent's prompt, refined from `observe()`. Why: no usage data exists yet; the proxy feeds
  real usage. Cost if wrong: a step down a little early or late in the first prompts of a session.
- Library Phase 3. When either model has no price, the session stays on the current model. Why: a step
  down cannot be shown to pay. Cost if wrong: a custom unpriced model is held for a conversation; the
  reason says so and `step_down: "always"` turns it off.
- Library Phase 3. Fail open is off by default in the Python API. Why: a library user should see a
  failure rather than routing that quietly ignores the prompt. Cost: the proxy must turn it on.
- Library Phase 3. A follow-up's `Route.score` is the task's score, not its own; the reason gives its
  own. Why: the score shown should be the one the decision used. Cost if wrong: a reader of the log sees
  the task's level against a short prompt; `followup` is true on those lines.
- Library Phase 7. The MCP server is written on the standard library, not the official MCP SDK the
  spec names. Why: the SDK brings pydantic, anyio, starlette, uvicorn and httpx into a library whose
  other dependencies are few, and only stdio and four methods are needed; the real Claude Code is
  driven against it in a test. Cost if wrong: a new protocol feature means work by hand; the
  supported versions are listed in `mcp.py`.
- Library Phase 7. A sixth tool, `use_profile`, beside the spec's five. Why: "spend less" is most
  often a profile, and without it Claude would have to rewrite the tiers and every type setting.
  Cost if wrong: one more tool in the list Claude Code loads on demand.
- Library Phase 7. The tools write the project's file by default, as the spec says, but take
  `scope: "user"` when the person asks for their own settings; `imr plugin install` writes the
  project's Claude Code settings by default and takes `--user`. Why: "only" would leave no way to
  change one's own settings by asking. Cost if wrong: a person who meant their own settings gets a
  project file; the result names the file it wrote.
- Library Phase 7. A new project settings file is created at the top of the git repository, not in
  the folder `imr` or Claude Code was started in. Why: a change asked for from `src/` would otherwise
  apply to `src/` only. Cost if wrong: outside a repository it is still the current folder.

## Deferred minors (found in the final review, not fixed)
- A crash between a paid smoke or retry reply and its save pays for that one reply again.
- `start_labeling.sh` writes `dataset/labels.jsonl` on a spread FAIL too (it never pushes it), and
  `start_training.sh` does not check the label report says PASS.
- `start_training.sh` stops at the commit step if the model report did not change.
- The best epoch's weights are saved before the epoch's training state.
- The check's stop after 14 updates lands on an epoch boundary on 200 prompts, so a mid-epoch resume
  is proven by the tests, not by the check.
- `max_batches=0` means no limit; "again" runs count their tokens twice in the estimate; a bake-off
  budget stop names LABEL_BUDGET_USD; a short source in `draw_sample` gives a traceback;
  `hub.signed_in` is unused.
