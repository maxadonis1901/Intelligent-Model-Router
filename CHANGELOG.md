# Changelog

All notable changes to Intelligent Model Router. The format follows
[Keep a Changelog](https://keepachangelog.com), and versions follow
[Semantic Versioning](https://semver.org).

## Unreleased

### Added

- A website: a live funnel of prompts through IMR-MODEL to Haiku, Sonnet, Opus and Fable, what
  happens to one prompt, the 24 kinds of work, a bill calculator and the results.
- `./publish_model.sh --card-only`: rebuild the Hugging Face model card and upload it with its banner,
  never the weights.
- A code of conduct, a changelog, a notice file, issue and pull request templates, and Dependabot.
- A choice of scorer in `imr setup` and the `scorer` setting: IMR-MODEL on your machine (the default),
  or, with no download, jev by TypeSafe or OpenAI's Decisions API, which receive each prompt and bill
  per token. A key typed into setup is kept in `keys.env`, readable by you alone; `imr doctor` checks
  it. If the API cannot answer, the prompt goes to `default_model`.
- Setup's last question: route only the sessions started with `imr claude`, or every Claude Code
  session in your terminal (a `claude` alias). Choosing the first takes out an alias setup added.
- A demo of one Claude Code conversation being routed, on the website and in the README: easy asks on
  Haiku, a refactor up to Opus, a failing test down to Sonnet, a data race up to Fable and a quick
  question back to Haiku, all from imr's real output. `scripts/gen_demo_svg.py` draws the README's.
- Docs on the website: every guide and report from `docs/` as its own page, with a sidebar, a list of
  sections and previous and next links. `scripts/gen_site_docs.py` builds them, and `scripts/check.sh`
  and CI fail when they no longer match `docs/`.
- The model card shows what each profile saves against all-Opus (checked against the library by a
  test), the files in the repository, links to the docs and a citation.
- The README, the website and the PyPI page link the docs, the model and the dataset on Hugging Face.

### Changed

- The settings files' `$schema` link now points at the schema file itself, so editors can fetch it.
- The banner drops its "the model is laya" caption.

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
