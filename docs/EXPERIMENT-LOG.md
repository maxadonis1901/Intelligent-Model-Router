# Experiment log

Dated entries for every data, labelling and training run: command, seed, git commit, inputs,
outputs, cost, and software versions. Newest last.

## 2026-11-25. Environment recorded (no run yet)
- Machine: Apple M2 Pro (10 CPU cores, 16 GPU cores, Metal 4), 16 GB RAM, macOS 26.3 (25D125), arm64.
- Python 3.13.2 (also 3.12.9, 3.11.14 present), Node v22.17.1, npm 11.5.2, git 2.50.1.
- Claude Code 2.1.332, gh 2.96.0, uv not installed.

## 2026-11-25. Dataset build (IMR-27)
- Command: `cd training && ../.venv/bin/python -m imr_training.dataset.build --offline`, run twice.
- Inputs: data/raw from the fetch of all 80 registered sources (log: data/raw/fetch.log), seed 20261125.
- Code: git 4d90824 (plus the short-agent dedupe fix, 04552ed).
- Output: 30,000 prompts (train 27,000, validation 1,500, test 1,500) and 420 gold, in data/build/.
  Duplicates removed: 3,495 exact and 6,741 near. Report: docs/DATASET-REPORT.md; ids of the gold
  set: gold/gold-ids.csv; sources: data/SOURCES.md.
- Repeatability: both runs gave identical sha256 for all five files
  (dataset.jsonl `338f7fbc21bed19e8b68f30743c4f3408cdf0808f84d7e43e0b2bf81197e0ddb`).
- Cost: none (no model calls). Versions: Python 3.12.9, numpy 2.5.5, pyarrow 26.0.1, huggingface_hub 2.4.0.

## 2026-11-28. Dataset v2 build
- Command: `cd training && ../.venv/bin/python -m imr_training.dataset.build --offline`, run twice.
- Inputs: data/raw from the fetch of every registered source (log: data/raw/fetch.log, no failures),
  seed 20261125. Code: git c4ec201.
- Output: `dataset/questions.jsonl` (30,000: train 27,000, validation 1,500, test 1,500; 23 types x
  1,280 plus 560 short follow-ups; 47.5 MB) and `dataset/gold.jsonl` (414). Duplicates removed: 4,623
  exact, 5,703 near. Report: docs/DATASET-REPORT.md; sources and rows used: data/SOURCES.md.
- Machine-written rows used: 0. Those sources only cover L1 to L4, where real prompts already fill
  the grid; short levels were filled from neighbouring levels with real prompts (listed in the report).
- Repeatability: identical sha256 on both runs (questions.jsonl
  `b6b98fdc21d1b02905e9248b14ad56ac0eecbdf8c15792588b31552fc286aef2`).
- Cost: none (no model calls).

## 2026-11-28. Dataset v2.1 build (after a quality audit)
- Why: a read of 3 random rows per source before labelling. Found: `agent_tool_use` had no prompt
  with tool definitions (all Mind2Web plus SNIPS and MASSIVE voice commands, some not requests at
  all); template poem requests; GovReport pieces cut mid-sentence; HumanEvalFix rows asking to pass
  "None" tests; HumanEval rows with two instruction lines; APPS rows needing a picture or carrying
  Codewars navigation text; NuminaMath rows starting "Example 6.".
- Changes: SNIPS, MASSIVE and instruction-poems moved to the excluded list; Mind2Web at most 256 per
  level; GovReport cut on paragraph (or sentence) edges; the other rows cleaned or dropped. Refetched
  apps, humaneval, humanevalpack, gov-report, numinamath, mind2web (version bumps).
- Output: 30,000 rows and 414 gold, as before. `agent_tool_use` is now Mind2Web 764 and tool-calling
  prompts 516 (xLAM, Glaive, When2Call at L1; Hermes and ToolBench at L4), all marked `synthetic`; the
  build lifted the 30% cap for that type, as its rules allow, and the report says so.
- Repeatability: identical sha256 on both runs (questions.jsonl
  `1949e87a41f4db6d68c669c4547849e685c937a249fb84532bb03ffc881fe926`, gold.jsonl
  `9e5d14d556f273e682e546579ad6e93b54f00ef445c8f2a5519d1435d4b16ece`).
- Cost: none (no model calls).

## 2026-12-05. Dataset v3 build (commit 4bb05c6)
- Why: the full review found no real prompts typed to a coding agent and few short asks like "what
  are my upcoming tasks". Both pools were added beside the grid; the 30,000 rows of v2.1 are unchanged.
- Added: 2,000 coding-agent prompts (SWE-chat, ODC-BY; only text a person typed, at most 3 per
  session, a whole session in one split, "implement the following plan" hand-offs capped) and 1,000
  short asks (CLINC150 raw utterances, CC-BY-3.0, spread over its 150 intents). The secrets filter
  (API keys, tokens, private keys, passwords in URLs, home paths with a user name) runs before any
  of these rows is kept; a matching row is dropped.
- Output: 33,000 prompts (train 29,700, validation 1,650, test 1,650) and 414 gold. Duplicates removed:
  4,623 exact, 5,699 near. The grid's 26,499 training rows fill 104 of the 115 type-by-level cells.
- Hashes: questions.jsonl `c31fd33fabce799578beed3b4817790eacc7022ffb855591159595421ac3b363`, gold.jsonl
  `6f5867cfe46b435386ad2c97112c383cc3e363537653a6b874ce5efd448422e7`.
- Cost: none (no model calls).
- Repeatability: two offline builds on 2026-12-05 gave the same two hashes, equal to the committed files.

## 2026-12-05. The short training check on the M2 Pro (fake labels)
- Why: prove the training path before the owner's real run; this laptop never trains for real.
- Run: `imr_training.model.check` with micro-batch 4 x accumulation 16, gradient checkpointing on,
  4 epochs over 200 prompts of a fake label set (2,000 rows), on the Apple GPU.
- Result: CHECK PASSED. It stopped after 14 updates, resumed mid-epoch in a fresh process, finished,
  kept epoch 1 as the best (the scores are meaningless on fake labels), fitted the output map on 65
  validation grid prompts, loaded the saved model the way users will, answered three prompts and
  scored 100 test prompts. 30.9 s per update on this laptop.
- Its files (`artifacts/model/check`, the pass stamp, `build/laya`) were deleted afterwards: the stamp
  belongs to this machine and the training data came from fake labels.
- Cost: none.
