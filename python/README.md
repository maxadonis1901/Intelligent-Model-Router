<!-- Written by scripts/gen_docs.py from the repository's README.md; edit that one. -->
# Intelligent Model Router

Most prompts don't need the strongest model. "Rename this variable" is done as well by Haiku as by
Opus, at a fraction of the price; "find the data race in this lock-free queue" needs the best you have.
`imr` reads each prompt with a small model on your own machine, decides how hard it is and what kind of
work it is, and sends it to the model it needs. You keep working as before.

It works with Claude Code, with tools that speak the OpenAI API, with command-line tools, and from
Python.

## Start

With Claude Code:

```sh
pipx install intelligent-model-router     # or: uv tool install intelligent-model-router
imr setup && imr claude
```

`imr setup` asks which profile you want and how to route, downloads the scoring model (about 840 MB,
once) and routes five sample prompts so you can see what it will do. `imr claude` starts Claude Code
with every prompt you type routed; the status bar shows where each one went. Your sign-in, your
messages and your tools are untouched: only the model changes.

You need Python 3.11 or newer on macOS, Linux or Windows. A GPU helps but is not needed. On Linux
without an NVIDIA GPU, install the smaller CPU build of PyTorch:

```sh
pipx install intelligent-model-router --pip-args="--extra-index-url https://download.pytorch.org/whl/cpu"
```

## What it does with a prompt

`imr route` shows the decision without sending anything:

```console
$ imr route "fix the typo in the README: it says 'recieve'"
haiku  (claude-haiku-5-5, effort medium)
  debugging 71% sure · trivial 0.07
  why debugging, 0.07 trivial: up to your 0.20 line, so haiku

$ imr route "Why does my React component re-render every time the parent's state changes?"
sonnet  (claude-sonnet-5-5, effort high)
  debugging 96% sure · moderate 0.43
  why debugging, 0.43 moderate: between your 0.20 and 0.60 lines, so sonnet

$ imr route "Design a sharded, multi-region rate limiter that stays correct under clock skew"
fable  (claude-fable-5-2, effort xhigh)
  architecture planning 70% sure · expert 0.95
  why architecture planning, 0.95 expert: above your 0.90 line, so fable
```

The score runs from 0 to 1 and is spread evenly: 0.8 means "harder than 80% of a broad mix of
prompts". The lines between models are yours to move. The default profile, `balanced`, sends the
easiest 20% to Haiku, the next 40% to Sonnet, then 30% to Opus and the hardest 10% to Fable, and keeps
security work at Sonnet or above. `imr profile use save-money` or `best-quality` changes the whole mix;
`imr settings` opens a page where you drag the lines and see which prompts move and what a mix of
prompts would cost. Or make your own profile: choose **Custom…** in `imr setup` (or `imr profile new`),
shape the tiers with the arrow keys while the cost and five sample prompts update, and name it. `imr
profile share NAME` prints a code that `imr profile import CODE` turns back into the same profile on
another computer. When Anthropic releases a newer Opus, Sonnet, Haiku or Fable, imr picks it up on its
own.

## How well it works

The scoring model was trained on 33,000 prompts, each labelled by two judge models, and tested on
prompts it never saw. The full figures are in the [model report](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/MODEL-REPORT.md).

| Check | Result |
|---|---|
| Scores spread evenly | Yes: each fifth of the scale holds 17.9% to 22.6% of test prompts (the mark was 15% to 25%). |
| Orders prompts as the judges do | Rank correlation 0.906, a little above the two judges' agreement with each other (0.893). |
| Prompt type | Matches the judges 90.9% of the time; 93.1% when it is at least 60% sure, which is 94% of prompts. |
| Twenty prompts a person ordered by hand | Agrees at rank correlation 0.99. |
| Real difficulty: exam questions it never saw, by how many of 112 open models get each wrong | Better than random and better than prompt length (0.115 against 0.070), but not by enough to be sure it beats length. Sending half of them to the cheap model by its score sends ones 45.4% of models get wrong, against 50.6% by length and 51.2% at random. |

The last row is the honest limit: the model judges how hard a prompt reads, and that is only partly
the same as how hard a task turns out to be. A short prompt about a subtle bug can score low.
`imr pin opus`, a rule ("anything mentioning migrations goes to Opus") or a setting per type covers
the cases you know about. [The roadmap](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/ROADMAP.md#known-limits) lists the other limits.

## Use it with

| | |
|---|---|
| **Claude Code** | `imr claude`. The proxy, shadow mode (log what it would do, change nothing), the status line, `imr why`, `imr pin`, `imr report`: [Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md). Ask Claude Code to change routing in plain words with [the plugin](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/integrations/claude-code/README.md). |
| **Tools that speak the OpenAI API** | The tool asks for the model `imr`; each prompt goes to the model you named for that level: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#tools-that-speak-the-openai-api). |
| **Command-line tools** | `imr run "…"` routes the prompt and starts the tool with that model: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#tools-that-take-a-model-on-the-command-line). |
| **Any language** | `imr serve` answers `POST /route` on 127.0.0.1 with the model and why: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#any-language-imr-serve). |
| **Python** | See below. |
| **Codex, Hermes, Pi, OpenCode, local models** | Setups for each, local models behind Claude Code, the model on its own, and how to change imr: [the guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md). |

```python
from intelligent_model_router import Router

router = Router()
route = router.route("add a retry to the uploader")
print(route.model, route.score, route.type)  # sonnet 0.2303 backend_logic
print(route.reason)
```

## What stays on your machine

- The scoring model runs locally. Your prompts are never sent anywhere to be scored.
- The proxies listen on 127.0.0.1 only and refuse requests from web pages.
- Your API key or sign-in passes through to the API you already use; imr never stores or logs it.
- The decision log is off until you turn it on, and keeps scores and reasons, not your prompts, unless
  you ask it to.

## Docs

- [Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md): start, what you see, modes, the proxy, troubleshooting.
- [Settings](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CONFIG.md): profiles, tiers, types, rules, fallbacks, every setting and environment
  variable.
- [Commands](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLI.md): every `imr` command and option.
- [Prompt types](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/TYPES.md): the 24 types and how to use them.
- [Other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md): OpenAI-style tools, command-line tools, any language, Python.
- [The guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md): every agent (Codex, Hermes, Pi, aider, OpenCode), local models, the
  library, the model on its own, and changing imr.
- [Roadmap](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/ROADMAP.md): what 0.1 does and does not do, and the known limits.
- How the model was made: [dataset](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/DATASET-REPORT.md), [labels](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/LABEL-REPORT.md),
  [model](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/MODEL-REPORT.md).

## Contributing and security

Bug reports and pull requests are welcome; [CONTRIBUTING.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/CONTRIBUTING.md) says how to set up and
run the checks. To report a security problem privately, see [SECURITY.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/SECURITY.md).

## License

The code is MIT licensed ([LICENSE](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/LICENSE)). The scoring model is published on Hugging Face under
Apache-2.0.
