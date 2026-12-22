# Changelog

All notable changes to Intelligent Model Router. The format follows
[Keep a Changelog](https://keepachangelog.com), and versions follow
[Semantic Versioning](https://semver.org).

## Unreleased

### Added

- **OpenAI Codex across the GPT models:** `imr codex`, with a ChatGPT plan or an API key. `imr connect codex`
  sets up the Codex app, the IDE extension and plain `codex`, and `--remove` undoes it.
- **Google Antigravity across the Gemini models:** `imr antigravity` (or `imr agy`), with a Gemini API key.
  `imr connect antigravity` sets up the desktop app.
- Both are tested against stand-ins, not yet with the real tools; see
  [Codex and Antigravity](docs/CODEX-ANTIGRAVITY.md).
- A Gemini-style side of the proxy, and `imr gemini` to see and change its models.
- A GPT and a Gemini model for each level, with their prices, so `imr openai models` is optional at
  OpenAI's own API. `--reset` goes back to them.
- `imr doctor` checks Codex, Antigravity and both sides. The plugin's `route_prompt` also names the GPT and
  Gemini models of the level it picks.

### Fixed

- `imr proxy stop` could leave the proxy running when the signal arrived at an unlucky moment.
- `imr proxy stop` did not end the proxy while the model was still downloading.

## 1.0.0 (2026-12-11)

### Changed

- The PyPI page shows the animated banner and the routed Claude Code conversation, as the GitHub
  README does.

### Fixed

- `imr report` listed a level twice (for example "expert" on two rows) when the log held it more than
  once. Each level now has one row.
- `imr doctor` no longer says the model is private or asks for a Hugging Face sign-in when it is not
  downloaded yet; it says `imr download` (about 800 MB, once).

## 0.1.0 (2026-12-11)

The first release. The code and the model are Apache-2.0; install it with
`pip install intelligent-model-router`.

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
- A choice of scorer in `imr setup` and the `scorer` setting: IMR-MODEL on your machine (the default),
  or, with no download, jev by TypeSafe or OpenAI's Decisions API, which receive each prompt and bill
  per token. A key typed into setup is kept in `keys.env`, readable by you alone; `imr doctor` checks
  it. If the API cannot answer, the prompt goes to `default_model`.
- Setup's last question: route only the sessions started with `imr claude`, or every Claude Code
  session in your terminal (a `claude` alias). Choosing the first takes out an alias setup added.
- A website: a live funnel of prompts through IMR-MODEL to Haiku, Sonnet, Opus and Fable, what
  happens to one prompt, the 24 kinds of work, a bill calculator, the results, and a demo of one
  Claude Code conversation being routed, all from imr's real output.
- Docs on the website: every guide and report from `docs/` as its own page, with a sidebar, a list of
  sections and previous and next links.
- The model and its training data on Hugging Face: IMR-MODEL, with a card that shows what each
  profile saves against all-Opus, and the dataset of 33,410 labelled prompts (CC BY-SA 4.0).
- `./publish_model.sh --card-only`: rebuild the Hugging Face model card and upload it with its banner,
  never the weights.
- A code of conduct, a notice file, issue and pull request templates, and Dependabot.
