# Roadmap

What version 0.1 does, what it does not, and what may come next. Nothing below "Later" is promised;
say in an issue which of these would help you most.

## In 0.1

- The scoring model: 24 prompt types and a complexity from 0 to 1, spread evenly over a balanced mix
  of prompts, with how sure it is of each. Runs on your machine (NVIDIA GPU, Mac GPU or CPU).
- Routing: four profiles, your own tiers, per-type settings, rules, fallbacks, unsure handling,
  follow-ups and step-down that waits until it pays.
- Claude Code: a local proxy (`imr claude`), shadow and launcher modes, the status line, and a plugin
  for asking about and changing routing in plain words.
- Since then: [Codex and Antigravity](CODEX-ANTIGRAVITY.md), with GPT and Gemini models for each level. Not
  yet run with the real tools.
- Other tools: an OpenAI-style proxy, `imr run` for command-line tools, `imr serve` for any language,
  and the Python `Router`.
- `imr settings`, a page in your browser for every setting, with what each change does.
- The decision log, `imr why` and `imr report`.

## Not in 0.1

- **An npm package.** Python only for now; `imr serve` answers any language over HTTP.
- **A smaller, faster model** (ONNX, 8-bit). The PyTorch model is about 840 MB and needs about 2.5 GB
  of memory while loaded.
- **Spend budgets** that lower the lines by themselves as you near a limit.
- **Other providers' models inside Claude Code.** The Claude Code proxy chooses among Claude models;
  Codex, Antigravity and other tools use the proxy's OpenAI and Gemini sides.
- **LiteLLM, LangChain and Vercel AI SDK adapters.** Their OpenAI-compatible clients can use the
  OpenAI-style proxy today.
- **Moving up after a failure**, such as a test or command failing on a cheaper model's change.

## Known limits

- **How hard a prompt is, not how hard the task turns out to be.** The model reads what you typed,
  not your codebase. A short prompt about a subtle bug can score low; `imr pin`, a rule or a type
  setting covers the cases you know about.
- **Real difficulty is only partly proven.** On exam questions the model never saw, its order matches
  how many of 112 open models get each one wrong better than random, and better than prompt length
  but not by a margin the test can be sure of. As a router it still helps: sending half the questions
  to the cheap model by its score sends easier ones than by length or at random. The
  [model report](MODEL-REPORT.md) has the figures.
- **English only.** The base model and every training prompt are English. A prompt in another language
  still gets a score, but nothing has tested it.
- **512 tokens.** A longer prompt is read as its start and its end, which is where the ask usually is.
  Pasting a long log before a one-line question works; a request buried in the middle may be missed.
- **Bedrock and Vertex** are not routed by the proxy.
- **Which GPT or Gemini model suits each level is a judgement,** by price and by what their makers say.
  Nothing has measured it yet.
