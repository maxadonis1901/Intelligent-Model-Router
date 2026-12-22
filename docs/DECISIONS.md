# Decisions

Each entry: date, decision, why, and whether it departs from the brief (docs/SPEC.md).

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

## 2026-11-25. Gate 0 answers (given in chat)
- GitHub remote: https://github.com/sherwinvishesh/Intelligent-Model-Router (private, was empty). Added as
  `origin`; pushing is allowed from here on.
- Training: on this laptop (M2 Pro, 16 GB, MPS), not Kaggle. This overrides my recommendation. Training
  code will be built for MPS with small batches, gradient accumulation, frequent checkpoints and resume,
  and the run will need the Mac kept awake (`caffeinate`).
- Model and dataset go to Hugging Face later (Gate 5, as planned).
- Spend cap: not answered, so the default `LABEL_BUDGET_USD=80` stands until changed.

## 2026-11-25: Labelling and training code written before Gates 1 and 3
The person asked (in chat) for the batch labelling and training code to be written now, alongside
the dataset. Only code and free checks happen early: no paid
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
- **Type** is a `choice` over the type names (24 since 2026-11-27). Resolved rows train one-hot;
  unresolved rows trained 50/50 until 2026-11-27, when they were dropped (see below).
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

## 2026-11-28: Clara removed
The owner asked to remove Clara from the project ("delete .clara and everything in regards to it").
Deleted the board (`.clara/`), its skill, `.mcp.json`, `package.json` (it held only `clara-ipm`) and
`docs/CLARA-FEEDBACK.md`, and took the Clara parts out of the brief (B1, Part E, the board steps at the
gates). Progress lives in `docs/PROGRESS.md`; decisions here. Departs from brief: yes, by the owner's choice.

## 2026-11-27: Type list v2 (24 types)
The owner chose 24 types (23 named + `other`) over the brief's 15, so fewer prompts land in `other`.
Order in `schema/types.json` is the model's label order. The 24 names take 104 of Laya's 192 option
tokens; `laya_data.check_options` stops training if any option would be cut or merged.
Departs from brief: yes.

## 2026-11-27: Dataset v2: 30,000 real prompts, tracked in git
- 23 types x 1,280 (256 per level L1-L5) + 560 short follow-ups = 30,000; splits 27,000/1,500/1,500;
  gold 18 per type.
- Human-written first, always filled to 30,000 (owner). Fill order per cell: human rows of that level,
  machine-written public rows (at most 30% of a type, flagged `synthetic: true`), human rows of nearby
  levels, then the cap is lifted. No prompts written by this project (templates and short-command
  generators removed). Benchmark rows without an instruction get a one-line framing from `wrap.py`.
- Sources whose text may not be republished (DebugBench, CNN/DailyMail, XSum, OPUS-100) and recipe-only
  sources are excluded. Mind2Web is used under its licence as recorded in `data/SOURCES.md`.
- The questions live in `dataset/` (questions, gold, labels, README) so a fresh clone can train.
Departs from brief: yes (the brief kept data out of git and allowed templates).

## 2026-11-27: Judge prompt v2 and the type rule
- One-line reply `type,complexity`; types grouped with tie-break rules, `other` marked rare, ten anchors
  from 5 to 95 and an instruction to use the whole scale and exact numbers.
- The 115-prompt smoke test samples every type and level and warns if one band holds over 45% of a
  judge's scores or fewer than four bands are used.
- complexity = (A + B) / 200. The type is kept only when both judges agree. **Rows where they disagree
  are skipped in training and evaluation** (owner: "skip them in training"); no manual review, no
  tie-break by source. Their complexity stays in `dataset/labels.jsonl`. This replaces the 50/50 soft
  type target recorded on 2026-11-25.
Departs from brief: yes.

## 2026-11-27: Labelling safety
- The judge SDKs are declared (`training[label]`); they were missing, so a real run would have failed.
- At most `labelling.max_in_flight` (4) batches per judge at once; the spend cap is checked over the
  whole remaining run before anything is sent.
- Out of credits (Anthropic 402 / billing_error / "credit balance"; OpenAI insufficient_quota and
  billing codes) stops cleanly with exit 6; rerunning continues and nothing is paid twice.
- A batch the provider rejects is shown with its reason and resubmitted; two in a row stop with exit 7.
- Claude's system prompt is cached (5-minute TTL, priced in `costs.py`); `max_tokens` is 24.

## 2026-11-28: Training on the M4 Max, the owner uploads
- `./setup.sh` makes `.venv`; `./start_training.sh` reads `dataset/labels.jsonl`, refuses pending rows,
  and picks batch settings from memory: 48 GB or more gives micro-batch 8 x 8 with gradient
  checkpointing off, otherwise 4 x 16 with it on (64 prompts per update either way). The plan said
  16 x 4; 8 x 8 was chosen because two questions per prompt double the sequences per step and 16 x 2
  sequences of 512 tokens without checkpointing risks running out of unified memory.
- It ends with `eval.model`: the test split next to the baselines (both on agreed rows only).
- `./publish_model.sh` builds a model card, asks private or public, confirms, and uploads
  `artifacts/model/<run>/final` to `<hf user>/intelligent-model-router-engine` with `HF_TOKEN` from
  `.env`. `--dry-run` uploads nothing. The agent never runs training or the upload.
Departs from brief: yes (the brief had the agent train and publish).

## 2026-11-28: OpenAI at $50, cached prompt, no extra output
- Owner: "I will put 50 in gpt side, so if it is out of tokens, stop", only type and complexity out,
  caching on the OpenAI side, efficient prompts.
- Per-account caps (the OpenAI default removed on 2026-12-05, see below): `OPENAI_BUDGET_USD` (default 50) and `ANTHROPIC_BUDGET_USD`, checked with the total
  cap over the whole remaining run before any batch, then before each one. Out of credits still stops
  with exit 6.
- The OpenAI system prompt moved from `instructions` (billed uncached on every GPT-6.2 request) to a
  cached first developer message with an explicit breakpoint. Judge prompt v3 is 1,120 tokens: a
  shorter one would never be cached, and cached tokens cost 0.05x, so v3 costs less per request than
  v2 did. The added lines are tie-break rules and anchors, which should also raise agreement.
- Output stays one line `type,complexity`. Hidden reasoning cannot be turned off on `gpt-6.2-sol`; it
  runs at `low`, the prompt asks for an immediate answer, and the smoke test measures it.
- Judge prompts are not truncated: prompts average 264 tokens (99th percentile 1,445), so cutting them
  would save under 1%.

## 2026-11-28: Tool-calling prompts in agent_tool_use
A router in an agent harness mostly sees prompts that come with tool definitions, and the v2 build
had none (Mind2Web was 80% of the type, the rest voice commands). SNIPS, MASSIVE and the template
poem set are dropped, and Mind2Web is held to 256 per level. The free cells are filled by the
existing machine-written tool-calling sources, so `agent_tool_use` is 40% `synthetic` (the only type
with any). This goes past the 30% share for that one type through the build's existing cap-lift rule;
every such row is flagged, so it can be filtered out later.

## 2026-12-05: Complexity spread evenly, labels proven before the big spend
Owner: complexity must be "properly distributed", not "a normal graph" around 0.5; verify
everything before paying for labels and a long training run; train on the office M4 Max (64 GB).
- **Labels flat by construction.** The judges' numbers only put prompts in order; the final score is
  the prompt's place in that order, fixed on the balanced part of the training split. A score of 0.8
  means "harder than 80% of a balanced mix of prompts".
- **Model output flat by construction.** A rising map fitted on balanced validation prompts ships
  with the model and is always applied. Pass mark on unseen test prompts: each band 15% to 25%.
- **The order must be real.** Three judge prompts are compared first (the bake-off, step 1 of `./start_labeling.sh`) on
  prompts with known difficulty; the winner is locked in `project.json` (`labelling.prompt_version`).
  Until then `./start_labeling.sh` refuses to start.
- **Changes the 2026-11-27 rule:** a row where the judges give different types now teaches
  complexity only (no type target). It is no longer left out.
- Dataset v3 adds real coding-agent prompts and short assistant asks to the 30,000.
Departs from brief: yes (rank-based complexity, bake-off gate, complexity-only rows).

### Judge prompt versions (Part 1, 2026-12-05)
`v3` is unchanged to the byte (sha256 `17b25d17...`). `v4` asks for five criteria (reasoning, scope,
knowledge, ambiguity, precision; 0 to 4 each) and then an overall 0 to 100 picked band first; reply
`type,R,S,K,A,M,overall`. `v4r` is v4 with one reason line first. Each run folder
(`artifacts/labels/<version>/`) belongs to one version: the version is written into `manifest.json`
before the first reply or batch is saved, and another version is refused (exit 9). Both judges'
criteria and reasons are kept in every label row.

### Training and evaluation (Parts 5 to 7, 2026-12-05)
- **The check gate.** `./start_training.sh check` (about 10 minutes) trains 200 prompts, stops,
  resumes in a new process, loads and scores the model and measures the speed. The long run refuses
  to start without a pass on that machine with those batch settings.
- **The training loop.** 5% warm-up, validation after each epoch, the best epoch is the final model,
  a run is known by file hashes so a moved folder resumes.
- **The output map.** 21 points fitted on the balanced validation prompts after training, shipped as
  `output_map.json`; the predictor and the upload refuse a model without it.
- **One rule for every row, everywhere.** Complexity is trained and evaluated on every answered row,
  the type only where both judges agreed.
- **The model report.** `docs/MODEL-REPORT.md`: spread PASS or FAIL first (balanced test prompts
  only), then order against the labels with the judges' own agreement as the ceiling, type, every
  pool and cut prompts, real difficulty on EmbedLLM's test questions not in our dataset (against
  prompt length and random, with a cost-against-quality routing curve), and twenty prompts to read.
Departs from brief: no (the brief asks for evaluation against baselines; this adds to it).

### Two labelling commands (2026-12-05, the owner's request)
- **`./test_labeling.sh`, then `./start_labeling.sh`.** The first sends one short prompt to each judge
  and lists one batch (under a cent). The second asks nothing: the bake-off (only while no prompt is
  locked), the smoke test, every batch, finalize, commit and push. `start_bakeoff.sh` and
  `finish_labeling.sh` are gone.
- **Every stop names its reason and how to continue**; rerunning continues and never pays twice. A
  NO-GO and a spread FAIL still stop: rerunning cannot change them.
- **A provider that does not answer is retried for about an hour** (every 5 minutes, 12 passes) before
  the run stops with exit 4. A drop in the middle of a download or a batch listing counts too.
- **A refused key, account or model is exit 12** with the key's name and the model, not a traceback.
- **Money is a guard, not a budget**, per the owner ("forget about the money"): `LABEL_BUDGET_USD`
  defaults to 300 against a runaway bug, the OpenAI default of 50 is removed (an empty account stops
  the run cleanly with exit 6), the bake-off keeps its 25.
Departs from brief: yes, the brief's labelling cap default of 80 USD (SPEC step list) is now 300,
on the owner's instruction. Superseded the same day by "No spend caps" below.

### No spend caps (owner, 2026-12-05)
- **Every cap and estimate is gone**, per the owner ("remove all the budgeting ... I am willing to
  pay"): `LABEL_BUDGET_USD`, `BAKEOFF_BUDGET_USD`, `OPENAI_BUDGET_USD`, `ANTHROPIC_BUDGET_USD`, the
  cost estimates and the per-prompt token counting they needed. The run sends what is missing, batch
  by batch, and reports what was paid from the providers' usage only.
- **What stops a run is unchanged**: no answer for an hour (4), an unclear batch after a crash (5),
  no credits (6), two rejections (7), a refused key or model (12). Ctrl-C is now a clean stop, exit
  130, with no traceback; rerunning collects batches already sent and sends nothing twice.
- Same judges and models: Claude `claude-sonnet-5-5`, OpenAI `gpt-6.2-sol`.
Departs from brief: yes, the brief asks for a hard spend cap; the owner removed it. SPEC.md is
unchanged.

### One question at a time, three scripts (owner, 2026-12-05)
- **The batch APIs are gone**, per the owner ("just send to the llm judges ... batch by batch ... save
  every 25 questions"). Each question goes through the normal API to both judges at once; the answers
  are kept in memory and appended to `replies/<judge>.jsonl` every 25 questions and on any stop. A
  rerun reads those files and asks only what is still open. Batches failed for the owner on OpenAI's
  queued-token limit, and a run that answers question by question is simpler to follow and resume.
- **Same judges, models and prompts**: Claude `claude-sonnet-5-5`, OpenAI `gpt-6.2-sol`, v3/v4/v4r.
  The normal API costs about twice the batch price; the owner accepted it.
- **Started from zero**: the earlier run folders under `artifacts/labels/` were deleted on the owner's
  instruction. Batches already sent to the providers under the old design may still finish and bill;
  they can be cancelled in the providers' consoles.
- **Three scripts instead of one**, per the owner: `./start_bakeoff.sh` (lock the judge prompt),
  `./start_labeling.sh` (label; rerun it if it stops), `./finalize_labeling.sh` (final labels, report,
  commit and push). Their shared stop messages are in `scripts/labeling-lib.sh`.
- **The smoke test is gone**: the bake-off already measures agreement and spread on 600 prompts with
  the locked prompt, and the live progress line shows what is spent. Exit codes 5 and 7 (unclear batch
  after a crash, two batches rejected) no longer exist.
- A reply that cannot be read gets one more try (2 in all) before the question is failed for that
  judge, as before.
Departs from brief: yes, the brief asks for the batch APIs (SPEC B5, Step 2) and a smoke test with
the normal API at Gate 2; the owner replaced both. SPEC.md is unchanged.

### The dataset on Hugging Face, private (owner, 2026-12-06)
- Uploaded to `sherwinvishesh/intelligent-model-router-dataset` as a **private** dataset; it goes public
  with the model when the libraries ship. One file per split (train, validation, test, gold), each row the
  prompt with its source, licence, attribution and both judges' labels; the label and bake-off reports
  and `SOURCES.md` beside them. Licence CC BY-SA 4.0 (Stack Exchange rows require share-alike); every
  row keeps its own licence and credit.
- 4 rows from old Stack Exchange posts holding a private key or bearer token (almost certainly examples)
  are left out of the Hugging Face copy only. `dataset/` and training are unchanged.
Departs from brief: no (SPEC: weights and dataset live on Hugging Face).


### The library: pip only, PyTorch, a local proxy, Fable with Opus as fallback (owner, 2026-12-07)
- **Python only.** The npm library (SPEC Step 7), its shared test vectors and parity checks are
  dropped.
- **PyTorch through laya** is the default engine. ONNX comes later only if speed or install size
  calls for it.
- **Fable is the top tier**; when it is not available on the account or is overloaded, the request
  goes to **Opus**. Fallback chains are configurable; with none set, the error is passed through.
- **A local proxy is the main Claude Code integration**, because hooks cannot switch the model and a
  launcher picks once per session. It fails open, routes only typed prompts, and keeps the model
  within a task for the prompt cache. The launcher and shadow mode stay as options.
- **Hassle-free setup**: `pip install intelligent-model-router`, then `imr setup` (at most three
  questions). No install script.
- **Profiles** (Best quality, Balanced, Save money, Max savings) and **Custom**, with a local settings
  page as the main way to customise, plus a terminal wizard and one-line commands.
- **Complexity confidence** is kept only if the test split shows it flags wrong scores.
The full plan is kept locally by the owner, not in the repository.
Departs from brief: yes (SPEC Steps 5 to 8: npm, ONNX default, presets, hooks and launcher only).
SPEC.md is unchanged.

### The library: what the checks found (Phase 0, 2026-12-07)
- **Speed on this laptop (M2 Pro)**: the model loads in about 5 s and scores a prompt in about 66 ms on
  the Mac GPU (about 180 ms on CPU), using about 2.5 GB of memory. So the proxy keeps the model loaded
  and frees it after a quiet spell.
- **Python 3.11 to 3.13**: the PyTorch and transformers releases laya needs no longer support 3.10.
- **Claude Code talks to the proxy** through `ANTHROPIC_BASE_URL`, set in the shell or in a settings
  file's `env` key (both checked against a local stand-in server; nothing reached Anthropic). It sends
  `POST /v1/messages?beta=true` after a `HEAD /api/hello`, with the sign-in as a bearer token and
  `oauth-2025-04-20` in `anthropic-beta`; the proxy passes both through untouched and never stores them.
- **One body for every model**: Claude Code sends adaptive thinking to Haiku, Sonnet, Opus and Fable
  alike and only changes the effort (Haiku medium, Sonnet and Opus high, Fable xhigh). A routed request
  changes `model` and sets the effort Claude Code would have sent for that model; nothing else.
- **A new typed prompt** is found from the body: the last user message holds text and no tool result.
  `x-claude-code-prompt-id` is used when present but `claude -p` does not send it.
  `x-claude-code-session-id` groups the requests of one session.
- **History is never edited.** Changing earlier messages, the system prompt or the tools breaks the
  thinking check (a 400 on Fable). Changing only the model is allowed: thinking another model cannot
  read is left out by the API without error or charge. So a step down loses that reasoning, and the
  prompt cache is per model; both are why the model is kept within a task.
- **Fallback is on errors before anything is streamed**: model not found or not allowed for the
  account (404, 403), overloaded (529) and rate limited (429, but not a spend cap) go to the next model
  in the chain (Fable to Opus by default). The reply's headers are held until the first event arrives,
  so a fallback is still possible; once streaming has started, an error is passed through.
- **Which models the account has** comes from `GET /v1/models` with the user's own sign-in.
Departs from brief: no.

### The library: routing settings and the decision order (Phase 2, 2026-12-07)
- **Complexity confidence is kept.** It is 1 minus the normalised entropy of the model's five level
  probabilities. On the 1,647 test prompts it flags a score more than 0.2 off at AUROC 0.774 (95%
  interval 0.739 to 0.805), better than distance from the middle of the scale alone (0.694), so it adds
  information. Below 0.2 (5.2% of prompts) a score is off by more than 0.2 in 42% of cases, against
  10% for the rest, and the true level is more often above the score (40%) than below it (27%). So the
  default is `unsure.below_confidence` 0.2 with `action` "escalate" (one tier up).
- **Type confidence stays at 0.6** for a type's own setting: types are right 90.9% of the time overall
  and 93.1% at 0.6 or more, which covers 94.3% of prompts.
- **Shares and lines are the same numbers.** A tier's share is its part of a balanced mix of prompts;
  because complexity is evenly spread over that mix, a 20% share is the line at 0.2. Real coding
  traffic is easier than the balanced mix (the coding-agent test group: 34% trivial, 16% simple, 16%
  moderate, 20% hard, 14% expert), so the lower tiers get somewhat more than their share there. The
  usage report will show a user's own split.
- **Profiles** are Best quality (Sonnet 20%, Opus 40%, Fable 40%; security and architecture at least
  Opus), Balanced, the default (Haiku 20%, Sonnet 40%, Opus 30%, Fable 10%; security at least Sonnet),
  Save money (Haiku 40%, Sonnet 45%, Opus 15%) and Max savings (Haiku 60%, Sonnet 35%, Opus 5%). A
  user's settings are stored as changes on top of a profile ("Custom, based on Balanced"). "Presets"
  are now "profiles" (`profile`, `IMR_PROFILE`); the format was not released, so nothing migrates.
- **Decision order**: a rule that says "always" a model; with no score, the default model; a type's
  "always" or own tiers (only if the type is at least 0.6 sure); the tiers; unsure (one tier up within
  the tiers in use); the type's "at least" and "at most"; the rule's "at least" and "at most" (a rule
  is the user's explicit word, so it wins over a type); context fit; fallback. Each step adds a short
  reason, e.g. "debugging, 0.71 hard: between your 0.60 and 0.90 lines, so opus".
- **Model order** for "at least" and "at most" comes from the tiers, with other models placed by their
  rank in the model list just below the first model ranked above them. So a local model in the tiers
  with no rank counts as weaker than Sonnet placed after it. A model used as a limit must have a place;
  any name works as a tier model or a fallback.
- **Prices, ids, context sizes and Claude Code's effort per model** live in `data/models.json`, which a
  config's `models` setting can change or add to. Unknown names are sent as the model id.
- **Saving** writes only the user's own file or the project file, checks the whole config before
  writing, and writes atomically; a new file gets a `$schema` line for editor checks.
Departs from brief: no.

### The library: the Python API, conversations and the log (Phase 3, 2026-12-07)
- **`Router` is the one object people use**: `route`, `route_many`, `score`, `score_many`, `session()`,
  `warm_up`, `unload`, `reload`. The model is loaded on first use under a lock, so many threads share
  one copy. Settings given in code are used on their own (with the defaults and the profile they name),
  so `Router({"profile": "save-money"})` behaves the same on every machine; `Router()` reads the files
  and `IMR_*` variables. The decision maker is now `policy.Policy` (`policy.py`); `router.py` is the API.
- **`Route` is the answer**: model, model id, effort, reason, type, score, level, confidences, and
  flags for follow-up, kept, pinned and fallback, plus an id. `Route.as_dict()` is the JSON that
  `imr route --json` and the log use; its keys are a stable contract.
- **Fail open is opt-in** (`fail_open=True`): when the model cannot run, the default model is used, rules
  still apply, the reason and `error` say why, and loading is not tried again for 60 seconds. Off by
  default so library users see the error; the proxy turns it on so a coding session never stops.
- **Follow-ups keep the task's level.** "continue", "now add tests", "that didn't work" score as trivial
  on their own and would drop a hard task to the weakest model halfway. A follow-up is a message of at
  most 12 words that opens with a word pointing back (or has no words, like "👍"); it only ever lifts a
  prompt to the level of the last prompt that was not a follow-up, never lowers one.
- **Moving up is always allowed; moving down waits until it pays.** A conversation is cached for the
  model in use, so staying reads it at a tenth of the input price; a weaker model has to write it in full.
  A step down happens when answering the next prompt on the weaker model, plus writing the stronger
  model's cache again if the conversation steps back up, costs less than staying. A prompt is assumed to
  take 6 requests of 2,000 new tokens and 600 output tokens each until the session sees real usage. With
  today's prices and the cache warm, Opus to Haiku pays up to about 36,000 tokens of conversation, Opus
  to Sonnet and Fable to Opus up to about 10,000; after 5 minutes idle the cache has expired, and a step
  down pays again. `session.step_down` can be "never" or
  "always" instead. A rule or a type's limit is never overridden by staying.
- **`model_source.variant` is replaced by `device`** ("auto", "cpu", "mps", "cuda", "cuda:N"; also
  `IMR_DEVICE`). There was only one variant, so the setting did nothing; the device is what people need
  to set on a shared GPU machine.
- **The decision log is off by default** (`log.enabled`, `IMR_LOG=1`). One JSON line per decision with
  its id, time, model, reason and scores, and the prompt's length; the prompt itself only with
  `log.prompts`. The file is readable by its owner only (0600, folder 0700), moved aside at 20 MB (so at
  most about 40 MB), and kept in the state folder: `IMR_STATE_HOME`, else `%LOCALAPPDATA%`,
  `~/Library/Application Support` or `$XDG_STATE_HOME`. A log that cannot be written is reported once and
  never stops routing.
Departs from brief: yes, one setting: `model_source.variant` became `model_source.device` (SPEC updated).

### The library: the proxy for Claude Code (Phase 4, 2026-12-07)
- **What is routed: only a prompt the person typed in the main conversation.** The rest of that task
  (tool results, a compaction, Claude Code retrying the same request) goes to the same model, so a task
  never changes model halfway and its cache stays warm. These pass on unchanged: background calls (sent
  without tools, like titles), subagents (Claude Code or the agent file picks their model), token
  counting, every other path, and every request while the proxy is off. Only `model` and the matching
  `output_config.effort` are changed; the history is never edited.
- **Subagents are told apart by the prompt id.** A subagent's conversation starts under the prompt id of
  the person's prompt that started it, which another conversation already owns. A new prompt id is the
  person, even when the tools changed (an MCP server added, then `/clear`). Without prompt ids
  (`claude -p`) a subagent is told apart by its tools, which differ from the main agent's.
- **After a compaction the task carries on.** Claude Code goes on in a new conversation that starts with
  the summary, under the same prompt id and with the same tools. It keeps the task's model and the
  summary is not scored. A subagent shares the prompt id but not the tools, so it is never taken for this.
- **Fallback only before anything has been streamed.** "Not available" (404, 403) marks the model
  unavailable for `proxy.remember_minutes` (60), and later prompts skip it. "Busy" (529, an
  `overloaded_error` event before the first content, or a 429 that is not about money) sends this prompt
  to the next model only. A spend cap and every other error go back to Claude Code unchanged, since
  another model would hit them too. The status line then reads `opus (fable busy)` or
  `opus (fable unavailable)`.
- **Fail open.** If the proxy's own routing fails, the request goes on unchanged; if the model cannot
  run, the default model answers (`Router(fail_open=True)`). If the API cannot be reached, Claude Code
  gets an API-shaped 502, so it shows its usual error and retries.
- **Proxy settings come only from your own settings file or the environment** (`proxy.port` 4747,
  `proxy.upstream`, `proxy.idle_minutes` 15, `proxy.remember_minutes` 60; `IMR_PORT`, `IMR_UPSTREAM`,
  `IMR_PROXY_IDLE`). A project file in a cloned repo could otherwise send your sign-in to someone else's
  address, so a project file that sets them is refused with a plain message. Routing settings are read
  again within 2 seconds of a file changing, before the next prompt; settings with problems keep the old
  ones in use and the status says why.
- **`imr on`, `off`, `pin` and `unpin` work through a small control file** in the state folder, read at
  most once a second, so a change applies from the next prompt without a restart. The proxy writes a
  status file next to it: whether it runs, its port, the profile, each Claude Code session's status
  line and the last 5 decisions. Neither file ever holds a prompt, a reply or a credential; both are
  readable by the owner only. The model is unloaded after `idle_minutes` without a prompt and loaded
  again at the next one.
- **Python's standard library only for HTTP** (`ThreadingHTTPServer` on HTTP/1.1, and `http.client` with
  a pool of 8 kept-alive connections). One local user and one upstream need nothing more, and the
  package adds no dependency beyond PyTorch and laya. Streams are passed on chunk by chunk as they
  arrive. If this ever needs many more connections, the HTTP side can move to asyncio without changing
  the routing side (`Proxy`), which knows nothing about HTTP.
- **Safety limits.** The proxy listens on 127.0.0.1 only. Its own pages (`/_imr/health`,
  `/_imr/status`) answer only when the Host is this machine and there is no `Origin` header, so a web
  page cannot read them. Any other request with an `Origin` header is refused (403): Claude Code never
  sends one and a web page always does, so a page cannot spend your sign-in through the proxy. Requests
  over 100 MB are refused (413), and a request cut short is never sent on. Sign-in headers pass through
  as they came and are never stored or logged; `-v` logs one line per routed prompt, without its text.
- **A changed request is written with ASCII escapes.** It is the same JSON, and a lone surrogate (a tool
  output cut through an emoji, which Claude Code sends as `\ud83d`) is written back as it came instead
  of stopping routing for the rest of that conversation.
- **Start-up skips the host's full-name lookup.** Python's `HTTPServer` looks up the machine's full
  name when it binds; on this Mac that took 35 seconds. The name is only used for CGI, so it is skipped.
- **`./test_proxy.sh` is the owner's check with the real Claude Code** (3 prompts, own state folder,
  the proxy stopped at the end). With the real model the three prompts score 0.02 (haiku), 0.46 (sonnet)
  and 0.93 (fable) on the balanced profile.
Departs from brief: yes, one point: settings layering. Proxy settings skip the project file (SPEC updated).

### The library: setup and the `imr` command (Phase 5, 2026-12-07)
- **One command, `imr`, grouped by what a person is doing:** start (`setup`, `claude`, `doctor`), while
  working (`status`, `on`, `off`, `pin`, `unpin`, `run`), prompts (`route`, `score`, `test`, `why`,
  `report`), settings (`config`, `profile`, `tiers`, `types`, `rules`, `fallback`, `models`) and the
  running parts (`proxy`, `serve`, `download`, `statusline`, `uninstall-hooks`). `imr` alone tells a new
  person to run `imr setup`, and everyone else the three commands they use most.
- **Fixed exit codes, listed in `imr --help`:** 0 fine, 1 failed, 2 wrong usage, 3 settings have
  problems, 4 the model cannot be had, 5 the proxy is not running or cannot start, 130 Ctrl+C. Every
  error is one plain line and an arrow with what to do next. `imr status` exits 5 when the proxy is
  stopped, so a script can test it.
- **`imr setup` takes about a minute:** profile, mode, the model download, a test on five prompts with
  the new settings, then the status line and the alias. Every question has a flag, so `imr setup --yes
  --profile balanced` runs unattended; without a terminal and without `--yes` it stops and says so
  instead of hanging. Answers can be piped in. Switching profile asks before it clears your own tiers
  or type settings. `--custom` adds tiers, a floor for security prompts, the default model and the log.
- **Three modes.** `proxy` (the default) routes every typed prompt. `shadow` changes nothing: the proxy
  logs what it would have done, and `imr report` shows what that would have saved, so a person can
  trust it before letting it decide. `launcher` routes only the first prompt and starts Claude Code
  with `--model`, for people who do not want a proxy at all.
- **Claude Code's files are touched only with consent, and never someone's own setting.** The status
  line is added to Claude Code's `settings.json` only when the person says yes; a status line they
  already have is never replaced (setup says how to call `imr statusline` from theirs). The first
  change keeps a copy, `settings.json.before-imr`. The `claude` alias goes in a marked block in the
  shell's startup file (zsh, bash, fish), added once. `imr uninstall-hooks` takes out exactly those two
  and leaves the settings, the log and the model. Both run imr by its full path, so they work when
  imr's folder is not on Claude Code's PATH.
- **`imr statusline` never fails.** Claude Code runs it after every reply; it prints one line and exits
  0 whatever it is given, with this session's model and level.
- **No account-models check.** The proxy does not ask the API which models an account has. A model the
  account cannot use answers 404 or 403 on its first prompt; the proxy falls back (Fable to Opus) and
  remembers it for an hour. One call saved per start, and nothing extra sent with the person's sign-in.
- **`imr proxy stop` only stops a process the proxy itself named.** A pid read from the status file alone
  may by now belong to another program, so in that case it says which pid and how to stop it by hand.
- **`imr claude` passes everything after `claude` to Claude Code**, options included (`imr claude -p
  "fix it"`, `imr claude --resume`). Claude Code's own subcommands (`mcp`, `config`, `update` …) and
  `--help` go straight through, unrouted.
- **`imr run` works with any tool** through the `command` setting (`aider --model {model} --message
  {prompt}`). The template is split into arguments first and filled in after, so a prompt is always one
  argument and never read by a shell; without `{prompt}` the prompt goes to the tool's stdin.
- **A project's settings file may change routing only.** `.intelligent-model-router.json` arrives with
  any repository a person clones, so it cannot set `command` or `target` (what `imr run` starts),
  `model_source` (which model files load), `proxy` (where requests and the sign-in go) or `log` (where
  prompts are written). Those come from your own settings, the environment or flags; a project file
  that sets one is refused with its name, before anything runs.
- **`imr serve` gives other languages the router over HTTP** on 127.0.0.1 (`POST /route`, `POST
  /score`, `GET /health`). A request with an `Origin` header or a foreign `Host` is refused, so no web
  page can use it.
- **`imr models update` fetches a newer model list** (ids and prices) from the repo. It is used only if
  it checks out (every model the profiles use, an id and numeric prices for each) and is newer than the
  one in the package; a package upgrade always wins over an older download. Until the repo is public
  this gets a 404, which it says plainly.
Departs from brief: yes, in names only. The brief's `init` is `imr setup` (`imr init` still works) and
`types clear` is `types reset` (`clear` still works). The brief's `run` passes extra arguments to Claude
Code; here that is `imr claude …`, and `imr run` is one prompt for any tool. `mcp` comes in Phase 7.

### The library: the settings page (Phase 6, 2026-12-07)
- **`imr settings` is a page in the browser, served by imr itself.** No web framework and nothing
  loaded from anywhere else: the standard library's HTTP server, one HTML file, one stylesheet and one
  script, all in the package. It stops when it is closed from the page or with Ctrl+C.
- **Only the browser imr opened can use it.** It listens on 127.0.0.1 only; every address starts with
  a random token made for that run (anything else is 404); a Host other than this machine is refused
  (DNS rebinding); a change must come from the page itself (same origin, a JSON body, which a plain
  form on another site cannot send). The Content-Security-Policy allows the page's own files only, and
  the page sets no inline styles, so it needs no `unsafe-inline`.
- **The browser is never handed the token.** A program's arguments can be read by anyone signed in to
  the same machine (on Linux, `xdg-open` and a browser it starts get the address that way). So `imr
  settings` writes a small file in a folder only you can open (0700, the file 0600) that leads the
  browser on to the page, opens that file, and deletes it when the page closes. The address is still
  printed in your terminal, for `--no-open`. A POST without an `Origin` header is still accepted: only
  programs, not browsers, leave it out, and they need the token anyway.
- **What the page shows is what routing does.** Every number on it comes from the same `load_config`
  and `Policy` that route prompts, run on the draft in memory: the lines, the sample prompts on each
  side, the cost against sending everything to Opus, a prompt typed in Try, and the last 200 logged
  prompts routed again. Nothing is written until Review and save, which lists each change first.
- **A file edited elsewhere is never overwritten.** The page saves with a fingerprint of the file as it
  read it; if the file changed since (by hand, or `imr config set`), the save is refused and the page
  offers to load the file again. After a save, Undo writes back what was there.
- **Edits keep the file small.** A setting moved back to what a lower layer gives (the profile, your
  own settings under a project's) is removed from the file, not written as a copy; choosing a profile
  clears the file's own tiers. Values that come from a lower layer are shown with where they come from.
- **The page opens even when the settings have problems,** so they can be fixed there: it lists them
  and draws from the layers below. A project file cannot gain `command`, `target`, `model_source`,
  `proxy` or `log` through the page either; the same check refuses them.
- **Colours keep to the model, not its position.** Haiku green, Sonnet blue, Opus orange, Fable
  violet, chosen so neighbouring stretches stay apart for colour-blind readers, with a darker step of
  each for dark mode. The label on a stretch is white or near-black, whichever reads better; every
  model's colour reaches 4.5:1 with one of them (a browser test measures it). A stretch too narrow for
  its name shows none; the table under the line names every model, so colour never carries meaning
  alone.
- **The lines work without a mouse.** Each is a slider: arrow keys move it by 0.01, Shift by 0.05,
  Page Up and Down by 0.10, Home and End to the ends, and each model keeps at least 1% of prompts.
- **The browser tests are optional.** `pip install 'intelligent-model-router[browser]'` and `playwright
  install chromium`; without them those tests are skipped and every other test still runs.

### The library: the Claude Code plugin (Phase 7, 2026-12-07)
- **Subagents can set their own model, so the plugin ships three.** A plugin agent's `model:` front
  matter is honoured (checked with Claude Code 2.1.337 against a stand-in for the API: the Haiku
  agent's requests named a Haiku model). `CLAUDE_CODE_SUBAGENT_MODEL` overrides them; the skill says so.
- **The MCP server is ours, on the standard library.** JSON-RPC 2.0, one message per line on stdio;
  `initialize`, `ping`, `tools/list`, `tools/call`; protocol versions 2024-11-05 to 2025-11-25, the
  client's echoed when known. Claude Code first sends `server/discover`, gets "method not found" and
  falls back to `initialize`. Arguments are checked against each tool's schema before it runs; a
  failed call is a result with `isError`, never a crash, and the server keeps answering.
- **Nothing but the protocol on stdout.** `imr mcp` keeps the real stdout for messages and points
  everything else (prints, warnings, libraries) at stderr, which Claude Code shows in its MCP log.
  Prompts are never logged.
- **The project is where Claude Code was started.** Claude Code starts the server in that folder and
  sets `CLAUDE_PROJECT_DIR`; the server uses it. Settings are read again before every call, so a file
  edited meanwhile, or a change made by the tools, applies from the next prompt.
- **Tool names in Claude Code are `mcp__plugin_intelligent-model-router_imr__<tool>`**, and Claude
  Code offers them as deferred tools that the model loads through ToolSearch. The skill pre-approves
  the three that only read.
- **Changes say what they did and what stops them.** Each change returns the file written, each
  setting before and after, the profile and tiers now in effect, and a warning naming the file when a
  higher layer (the project's file over the user's, the environment, flags) sets the same setting, down
  to the one type. A model name close to a known one is refused with "did you mean"; an unknown name
  in tiers is kept, with a warning. Results are compact JSON with the same data structured.
- **The model is loaded on first use and let go when idle**, after `proxy.idle_minutes` (0 keeps it).
  Before it is downloaded, a tool that needs it says to run `imr download`.
- **`imr plugin install` runs Claude Code's own `claude plugin install`** from this repository's
  marketplace (`.claude-plugin/marketplace.json`), for this project unless `--user` or `--local` is
  given. It warns when `imr` is not on PATH, since Claude Code could not start the tools.

### The library: the proxy for tools that speak the OpenAI API (Phase 8, 2026-12-07)
- **One proxy, two APIs.** The proxy that serves Claude Code also answers at `/openai/v1`, with the
  same router, settings, status, log and on/off/pin. Chat Completions and Responses are routed; every
  other path passes on to `proxy.openai.upstream` (default `https://api.openai.com/v1`) unchanged.
- **Only the model `imr` is routed.** A request for a real model id goes on as it came: tools make
  their own cheap calls (titles, commit messages, aider's "weak model") and choose those models on
  purpose. The short names in `proxy.openai.models` work as plain names for their ids.
- **The levels stay Claude's (haiku, sonnet, opus, fable); the person names an id for each.** imr ships
  no OpenAI ids: they change often and differ per account and gateway. With none named, `imr` gets a
  400 that says the one command to run. A level with no id is never chosen; the nearest one with an id
  answers, a stronger one first. An id may carry a reasoning effort (`null` removes the tool's own).
- **The map reloads while the proxy runs.** `imr openai models` applies from the next request (the
  settings are read again at the start of each plan, at most every 2 s). The upstream address is read
  at start; `imr openai upstream` says to restart.
- **The key passes through.** The tool's `Authorization` header goes to the upstream on each request;
  imr never stores, logs or sends it anywhere else. Only `proxy.openai.*` in the user's own file (or the
  environment, or flags) can set where requests go; a project's file may not.
- **Fallback before anything reaches the tool.** A model the key may not use (403 or 404 naming the
  model) is answered by its fallback chain, else by the nearest model with an id, and skipped for
  `proxy.remember_minutes`. A busy model (429, 503, an overloaded first event) is answered only by the
  chain; without one the error goes back and the tool retries. `insufficient_quota` is passed back:
  every model would refuse the same way.
- **A typed prompt is the last user message**, with only system or developer messages after it. A
  tool result last means the task goes on, so it keeps its model. A conversation is known by the
  tool's own id when it sends one (`prompt_cache_key`, else `user`) and its first user message; a
  Responses request naming `previous_response_id` joins the conversation of that reply.
- **Usage is logged but not priced.** imr has prices for Claude's models only; `imr report` counts
  these replies and says they are left out of the estimate. Streamed token counts are logged only
  when the tool asked for them (`stream_options.include_usage`); the proxy never changes a request's
  fields beyond the model and the effort.
- **`imr openai run` refuses an `OPENAI_BASE_URL` that points elsewhere** and says to make it the
  upstream, rather than quietly sending a gateway's traffic to OpenAI. It sets both `OPENAI_BASE_URL`
  and `OPENAI_API_BASE`, since older tools read the second.

### The library: docs, CI and packaging (Phase 9, 2026-12-07)
- **The code writes the reference docs.** `scripts/gen_docs.py` writes the command reference, every
  setting and environment variable, the profiles, the model list and the types into the docs, and
  writes `python/README.md` (the PyPI page) from `README.md` with each relative link made absolute, so
  links work on PyPI. A test fails when any of it is stale, and another when a link or anchor leads
  nowhere.
- **One version, kept in the code.** `__version__` in the package is read by the build; the Claude
  Code plugin's version must equal it (tested). 0.1.0 for the first release.
- **The tests never touch the person's own settings.** Every test runs with `IMR_*` cleared and
  `IMR_CONFIG_HOME` and `IMR_STATE_HOME` in a temporary folder.
- **Windows runs the same suite**, less the tests whose stand-ins are shell scripts and the checks of
  POSIX file modes (marked `posix_only`). The code paths they cover are the same on every system.
- **CI never downloads the model or calls a paid API.** The stand-in engine runs the tests; the real
  model is checked by a job started by hand (it downloads about 840 MB). The full matrix is 3 systems
  x 3 Pythons. While the repository is private these minutes are billed (macOS at 10x, Windows at 2x);
  CI runs only when a push touches the library, and a newer push cancels the older run.
- **The clean-install job tests the wheel, not the folder.** It builds, runs `twine check --strict`,
  installs the wheel into a new environment, runs `imr` from an empty folder, then runs the tests
  against the installed package.
- **Releases use PyPI trusted publishing**, with no token stored anywhere, from a `pypi` environment.
  It is off until the owner sets `PYPI_PUBLISH`, and refuses a tag that is not `v` + the version.
- **Licences:** the code and the model both Apache-2.0 (the code was MIT until 2026-12-07; the owner moved it to match the model).
- **The release workflow pins every action to a commit** and keeps no git credentials after checkout,
  since it is the one workflow that can publish.
- **What CI found on Windows, fixed for everyone there:** a command `imr` prints for you to type is
  quoted for the shell of that system (Windows quoting on Windows), and the proxy, `imr serve` and the
  settings page take their port exclusively, so a second `imr proxy run` is told the port is busy
  instead of quietly sharing it.
- **The proxy records what a reply cost before the reply's last event reaches the tool**, so the next
  request, sent the moment a reply ends, is routed knowing the conversation's size and cache.
- **A pinned model already downloaded is used without asking Hugging Face.** The default revision is a
  commit, which never changes, so starting the proxy or `imr route` needs no network once the model is
  downloaded. A branch (`model_source.revision: main`) is still asked for online, since it moves.
- **`-v` shows imr's own notes only.** Other libraries' notes stay out (Hugging Face's HTTP client logs
  every request it makes); their warnings still show.
- **`imr claude --version` and `--help` go straight to Claude Code**, like its subcommands: no proxy
  is started for them.

### The library: what the first setup by hand showed (2026-12-07)

- **Setup's five sample prompts are shown from stored scores**, the pinned model's own scores for
  them, so the table appears at once, before or without the download. A pause while the model scored
  them read as a prompt for input. A test checks the stored scores against the real model; a model of
  your own (`model_source.path`, another repo or revision) is still scored live.
- **The samples cover every model of the default profile** (Haiku, Sonnet, Opus, Fable), checked by a
  test.
- **Keys typed before a question is shown are dropped** (in a terminal only), so text typed while
  imr was busy never answers the next question. Piped answers are kept: they are given in advance on
  purpose.
- **A status line of your own can be wrapped.** Claude Code's model name is the one it asked for, so
  a routed prompt still showed Opus in a status line of the user's own. `imr statusline --wrap CMD`
  runs that command with the model that answered (left as it is when imr did not choose it: proxy
  not running, routing off, shadow mode), then prints imr's line; a command that fails, prints
  nothing or takes over 5 s is left out and imr's line still shows. Setup asks before wrapping;
  `--yes` alone leaves your line alone; `imr uninstall-hooks` restores the setting exactly.

### The library: your own profiles, and newer model versions (2026-12-07)

- **A profile of your own is a short text file**, one setting per line, in the `profiles` folder of
  the settings folder. Text rather than JSON so it can be read, mailed and edited by hand; it holds
  only the four profile settings (tiers, types, default model, unsure), never keys, paths or the
  proxy's settings, so sharing one shares nothing private.
- **Share codes** are `imr1.` plus the file's text, compressed and base64url-encoded, so a profile
  fits in a chat message. The prefix gives the format a version. A code is unpacked to at most
  20,000 characters, so a crafted one cannot blow up in memory; labels and notes are cut to size and
  terminal control characters are removed, since a shared profile's text is printed.
- **An import is checked against the models of the computer that imports it.** A model it does not
  have is refused with the name of the model to add, instead of being sent to the API as an unknown id.
  Built-in names are refused; an existing profile is replaced only with `--force`.
- **The editor is a full-screen view** with the tiers as one bar, the cost and the five sample prompts
  updating on each key. It keeps every tier at 1% or more, warns when a harder tier has a weaker model,
  and falls back to plain questions without a full terminal. Its state, its drawing and its key loop
  are separate, so tests drive it with a list of keys.
- **The proxy reloads a profile file when it changes**, like the settings files.
- **A model name means its family's newest version.** A new version of a family the list knows is
  learned from traffic once Anthropic has answered a request for it, so a version the account cannot
  use is never learned; `imr models update` also brings it. A new family needs a release, since its
  place among the others has to be decided.

### The library: a choice of scorer, and which sessions to route (2026-12-09)

- **Three scorers: `local` (IMR-MODEL, the default), `jev` and `decisions`.** The two APIs suit
  someone who does not want an 840 MB download or a model in memory. They receive every prompt and
  bill per token, so setup says so beside each choice and the default stays local.
- **One request per prompt asks two questions:** the type (a choice over the 24) and the complexity (a
  score over the five bands). Type rules keep working, at no extra cost, since output is free on both.
- **Their complexity is the expected band divided by four,** not stretched to an even spread like
  IMR-MODEL's: there is no calibration set for them yet. The README says the profiles' lines may split
  prompts differently.
- **Keys come from the environment first, then `keys.env`** next to the user's settings, written with
  mode 0600. Setup reads a pasted key without echo. No key, value or prompt appears in an error
  message, a log or a repr.
- **`scorer` is a user-only setting,** like `proxy` and `model_source`: a project file could otherwise
  send the user's prompts to a third party.
- **An API failure is a scorer failure:** with fail-open (the proxy) the prompt goes to
  `default_model` and is retried after a minute, as when the local model cannot load.
- **"Every session" is the shell alias, not Claude Code's settings.** Pointing `ANTHROPIC_BASE_URL`
  at the proxy in `~/.claude/settings.json` would break every session whenever the proxy is down;
  the alias starts the proxy each time. Choosing "only `imr claude`" takes the alias out again.

### The library: Codex and Antigravity (2026-12-22)

- **The same four levels for every company.** A profile, a rule or a pin then means the same in Codex and
  Antigravity as in Claude Code; `data/providers.json` maps each level to a GPT and a Gemini model with its
  price. The pairing goes by price and by what each maker says its model is for. Cost if wrong: a level
  answers better or worse than its Claude counterpart; one command changes it.
- **Shipped models count only at the company's own address.** Behind a gateway or a local server the ids
  mean nothing, so `imr` is refused there until the user names some.
- **Only the model `imr` is routed.** A tool's own background calls name a real model and pass unchanged.
- **`imr codex` passes its settings on the command line.** Codex's `-c` options take a whole provider, so
  the user's `config.toml` stays as it is. Changing files is a separate, reversible command, `imr connect`.
- **Codex with ChatGPT has a path of its own, `/chatgpt/v1`.** Its sign-in must reach ChatGPT's address and
  never the API's, and the path makes that certain without reading the token.
- **Antigravity goes through its gateway setting.** Its hooks cannot change the model, and the address
  variable for Gemini covers the command line only. The price is that a gateway needs an API key.
- **`imr connect antigravity` writes the key into Antigravity's settings,** since an app started from the
  Dock reads no shell variable. The file gets mode 0600, the key is masked on screen, and the user is
  asked first.
- **The proxy's stop signal only leaves a note** that the serving loop reads. Raising from the handler lost
  the stop when it landed in a clean-up callback. The process then ends without waiting for worker
  threads, so a model download cannot hold it open.
