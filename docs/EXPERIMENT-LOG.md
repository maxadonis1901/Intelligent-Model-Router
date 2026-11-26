# Experiment log

Dated entries for every data, labelling and training run: command, seed, git commit, inputs,
outputs, cost, and software versions. Newest last.

## 2026-11-25. Environment recorded (no run yet)
- Machine: Apple M2 Pro (10 CPU cores, 16 GPU cores, Metal 4), 16 GB RAM, macOS 26.3 (25D125), arm64.
- Python 3.13.2 (also 3.12.9, 3.11.14 present), Node v22.17.1, npm 11.5.2, git 2.50.1.
- Claude Code 2.1.332, gh 2.96.0, uv not installed.
- Clara: clara-ipm 0.1.0 (npm, local devDependency).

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
