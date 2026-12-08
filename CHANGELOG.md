# Changelog

All notable changes to Intelligent Model Router. The format follows
[Keep a Changelog](https://keepachangelog.com), and versions follow
[Semantic Versioning](https://semver.org).

## Unreleased

### Added

- A website: a live funnel of prompts through IMR-MODEL to Haiku, Sonnet, Opus and Fable, what
  happens to one prompt, the 24 kinds of work, a bill calculator and the results.
- `./start_comparison.sh` and `./test_comparison.sh`: the scoring model against free baselines, other
  routers and the judges, on exam questions with known difficulty and on our own test prompts.
- `./publish_model.sh --card-only`: rebuild the Hugging Face model card and upload it with its banner,
  never the weights.
- A code of conduct, a changelog, a notice file, issue and pull request templates, and Dependabot.

### Changed

- The code is Apache-2.0, like the model.
- Install steps use `pip install intelligent-model-router`.

## 0.1.0

The first release.

### Added

- IMR-MODEL, the scoring model: 24 prompt types and a complexity from 0 to 1, spread evenly over a
  balanced mix of prompts, with how sure it is of each. It runs on your machine (NVIDIA GPU, Mac GPU or
  CPU). Rank correlation 0.906 with the judges' order of difficulty; type accuracy 90.9%.
- Routing: four profiles (`balanced`, `save-money`, `max-savings`, `best-quality`), your own tiers,
  per-type settings, rules, fallbacks, unsure handling, follow-ups and step-down that waits until it
  pays.
- Claude Code: `imr claude`, a local proxy, shadow and launcher modes, the status line, and a plugin
  for changing routing in plain words.
- Other tools: an OpenAI-style proxy, `imr run` for command-line tools, `imr serve` for any language,
  and the Python `Router`.
- `imr settings`, a page in your browser for every setting, with what each change does.
- The decision log, `imr why` and `imr report`.
