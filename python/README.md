<!-- Written by scripts/gen_docs.py from the repository's README.md; edit that one. -->
<p align="center">
  <img src="https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main/docs/assets/banner.svg" width="100%" alt="Prompts pour through IMR-MODEL, a small model on your machine, and out to Haiku, Sonnet, Opus or Fable">
</p>

<div align="center">

# Intelligent Model Router

**Stop paying Opus prices for easy prompts.**

The right Claude for every prompt, chosen on your own machine.

</div>

`imr` is a free, open-source router. A small model on your computer reads each prompt you send, works
out what kind of work it is and how hard it is, and sends it to the cheapest model that will do it
well: Haiku for a typo, Sonnet for a bug, Opus for a hard one and Fable for a multi-region rate
limiter. You keep working as before. Your sign-in, your messages and your tools are untouched; only
the model changes. It works with Claude Code, with OpenAI Codex (GPT models) and Google Antigravity (Gemini
models), with tools that speak the OpenAI API, with any command line and from Python.

<div align="center">

<a href="https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-93F1F7?style=flat-square" alt="License: Apache-2.0"></a>
<img src="https://img.shields.io/badge/python-3.11%2B-9AE187?style=flat-square" alt="Python 3.11 or newer">
<img src="https://img.shields.io/badge/platforms-macOS%20%7C%20Linux%20%7C%20Windows-FBB65C?style=flat-square" alt="macOS, Linux and Windows">
<img src="https://img.shields.io/badge/scoring-100%25%20local-B9C8FF?style=flat-square" alt="Scoring runs locally">
<a href="https://github.com/sherwinvishesh/Intelligent-Model-Router#what-imr-can-and-cannot-do-on-your-machine"><img src="https://img.shields.io/badge/telemetry-none-9AE187?style=flat-square" alt="Telemetry: none"></a>
<a href="https://huggingface.co/sherwinvishesh/intelligent-model-router-engine"><img src="https://img.shields.io/badge/%F0%9F%A4%97%20Hugging%20Face-IMR--MODEL-FBB65C?style=flat-square" alt="IMR-MODEL on Hugging Face"></a>

**[Website](https://sherwinvishesh.github.io/Intelligent-Model-Router/)** ·
**[Docs](https://sherwinvishesh.github.io/Intelligent-Model-Router/docs/)** ·
**[Start in a minute](https://github.com/sherwinvishesh/Intelligent-Model-Router#start-in-a-minute)** ·
**[Guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md)** ·
**[Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md)** ·
**[Codex and Antigravity](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CODEX-ANTIGRAVITY.md)** ·
**[Commands](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLI.md)** ·
**[Settings](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CONFIG.md)** ·
**[Model report](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/MODEL-REPORT.md)** ·
**[Model on Hugging Face](https://huggingface.co/sherwinvishesh/intelligent-model-router-engine)** ·
**[Dataset](https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset)** ·
**[Contributing](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/CONTRIBUTING.md)**

</div>

<br>

| | At a glance |
| ---: | --- |
| **29%** | less than sending everything to Opus, with the default profile, which still gives the hardest 10% of prompts to Fable |
| **76%** | less with `max-savings`, where the easiest 60% go to Haiku |
| **0** | prompts sent anywhere to be scored with IMR-MODEL, the default. No account, no telemetry, no server of ours in the path |
| **24** | kinds of work it tells apart, from debugging and security to translation and small talk |
| **4** | Claude models it chooses among: Haiku, Sonnet, Opus and Fable. Or four GPT models in Codex, four Gemini models in Antigravity, or the ones you name |
| **0.906** | agreement with two judge models' order of difficulty, on prompts it never saw. The judges agree with each other at 0.893 |
| **33,000** | prompts it was trained on, each labelled by two judge models |
| **< 0.1 s** | to score a prompt on a recent Mac GPU, once the model is loaded |
| **1** | thing changed in each request: the model, and the effort that model gets. Never your messages, system prompt or tools |

## Watch it route a session

One Claude Code conversation, started with `imr claude` and never cleared. Two easy asks stay on
Haiku. A refactor jumps to Opus and its "continue" stays there. The next bug drops to Sonnet because
stepping down pays, a data race climbs to Fable, and a quick question falls straight back to Haiku.
Nobody picked a model.

<p align="center">
  <img src="https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main/docs/assets/demo.svg" width="100%" alt="One Claude Code conversation routed by imr: hi and a rename on Haiku, a refactor on Opus with its follow-up, a failing test on Sonnet, a data race on Fable with its follow-up, and a question about tasks back on Haiku">
</p>

Every model, score and reason above is imr's real output on the default profile, with a short
conversation in the cache; the two step-downs are the ones its cache maths allowed. The animation is
drawn by `scripts/gen_demo_svg.py`.

## Cheaper, and still right

**Cheaper.** Most prompts don't need the strongest model. "Rename this variable" is done as well by
Haiku as by Opus, at a fraction of the price. In a day of work most prompts are like that, and every
one of them sent to Opus is money spent for nothing. imr sends the easy ones down and keeps the hard
ones up, so the bill falls without you choosing a model by hand, prompt after prompt.

**Still right.** "Find the data race in this lock-free queue" still goes to the best you have. A
follow-up such as "now add tests" keeps the model of the task it continues; a conversation only moves
to a cheaper model when that pays, so your prompt cache stays warm. Anything you want fixed stays
fixed: pin a model, write a rule ("anything about migrations goes to Opus") or set a model per kind
of work. And before you trust it, shadow mode logs what it would have done and changes nothing.

<br>

<details>
<summary><b>Contents</b></summary>

- [Watch it route a session](https://github.com/sherwinvishesh/Intelligent-Model-Router#watch-it-route-a-session)
- [Cheaper, and still right](https://github.com/sherwinvishesh/Intelligent-Model-Router#cheaper-and-still-right)
- [Start in a minute](https://github.com/sherwinvishesh/Intelligent-Model-Router#start-in-a-minute)
- [What it does with a prompt](https://github.com/sherwinvishesh/Intelligent-Model-Router#what-it-does-with-a-prompt)
- [You decide where the lines go](https://github.com/sherwinvishesh/Intelligent-Model-Router#you-decide-where-the-lines-go)
- [Made for long sessions](https://github.com/sherwinvishesh/Intelligent-Model-Router#made-for-long-sessions)
- [How well it works](https://github.com/sherwinvishesh/Intelligent-Model-Router#how-well-it-works)
- [How it compares](https://github.com/sherwinvishesh/Intelligent-Model-Router#how-it-compares)
- [How it works](https://github.com/sherwinvishesh/Intelligent-Model-Router#how-it-works)
- [What imr can and cannot do on your machine](https://github.com/sherwinvishesh/Intelligent-Model-Router#what-imr-can-and-cannot-do-on-your-machine)
- [Use it with](https://github.com/sherwinvishesh/Intelligent-Model-Router#use-it-with)
- [Use it as a library](https://github.com/sherwinvishesh/Intelligent-Model-Router#use-it-as-a-library)
- [Develop](https://github.com/sherwinvishesh/Intelligent-Model-Router#develop)
- [FAQ](https://github.com/sherwinvishesh/Intelligent-Model-Router#faq)
- [More](https://github.com/sherwinvishesh/Intelligent-Model-Router#more)
- [Contributing](https://github.com/sherwinvishesh/Intelligent-Model-Router#contributing)
- [License](https://github.com/sherwinvishesh/Intelligent-Model-Router#license)

</details>

## Start in a minute

With Claude Code:

```sh
pip install intelligent-model-router      # or: uv tool install intelligent-model-router
imr setup                                 # about a minute
imr claude                                # Claude Code, routed
```

`imr setup` first asks what should score your prompts: IMR-MODEL on your machine (the default: free,
private, a one-time 840 MB download), or, with no download, jev by TypeSafe or
OpenAI's Decisions API, which receive each prompt and bill per token (see [scorers](https://github.com/sherwinvishesh/Intelligent-Model-Router#scorers)). Then it
asks which profile you want (or lets you make your own with **Custom…**), how to route and whether to
show the routed model in Claude Code's status bar, and shows where five sample prompts would go with
your new settings. Its last question is which sessions imr routes: only the ones you start with
`imr claude`, or every Claude Code session in your terminal (it adds a `claude` alias for that). It
changes nothing outside imr's own files without asking.

`imr claude` starts Claude Code with every prompt you type routed, and takes every option Claude Code
does (`imr claude --resume`, `imr claude -p "fix it"`). A Claude subscription and an API key both
work, and imr never stores either. The status bar shows where each prompt went:

```
imr · opus · hard 0.71 · debugging
```

You need Python 3.11 or newer on macOS, Linux or Windows. An NVIDIA GPU or a Mac GPU makes scoring
faster; a CPU is enough.

<details>
<summary>Linux without an NVIDIA GPU</summary>

Install the smaller CPU build of PyTorch:

```sh
pip install intelligent-model-router --extra-index-url https://download.pytorch.org/whl/cpu
```

</details>

Then, day to day:

```sh
imr why            # the last prompt: model, score, type and the reason in one line
imr pin opus       # every prompt to Opus for now, from the next prompt; no restart
imr unpin          # route again
imr off            # every request goes on exactly as Claude Code sent it
imr on
imr report         # where your prompts went this week, and what that saved
imr settings       # a page in your browser: drag the lines, see prompts move and the cost change
imr doctor         # checks everything and says what to do about each problem
```

`imr why` and `imr report` read the decision log, which is off until you turn it on:
`imr config set log.enabled true`. It keeps scores and reasons, not your prompts.

Or ask Claude Code itself: "where would 'add a retry to the uploader' go?", "spend less on easy
prompts", "always use Opus for security work here". That is [the plugin](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/integrations/claude-code/README.md):
`imr plugin install`.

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

Each prompt gets two things:

- **A score from 0 to 1, spread evenly.** 0.8 means "harder than 80% of a broad mix of prompts". So a
  line is a share of your traffic you can reason about: a line at 0.2 sends roughly the easiest fifth
  of prompts below it.
- **A type, one of 24**, with how sure the model is: `debugging`, `security`, `architecture_planning`,
  `writing_editing`, `translation`, `conversation` and the rest ([all 24](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/TYPES.md)). Settings
  per type let you say "security work never goes below Sonnet".

`imr route -v "…"` shows every step of the decision.

## You decide where the lines go

A profile says which share of prompts each model gets, easiest first:

| Profile | Where prompts go | Cost against all Opus |
|---|---|---|
| `balanced` (default) | Haiku 20%, Sonnet 40%, Opus 30%, Fable 10% | 71% |
| `save-money` | Haiku 40%, Sonnet 45%, Opus 15% | 38.5% |
| `max-savings` | Haiku 60%, Sonnet 35%, Opus 5% | 24% |
| `best-quality` | Sonnet 20%, Opus 40%, Fable 40%: no Haiku | 131% |

<sub>Costs are for a balanced mix of prompts at the shipped prices. `imr settings` shows what your mix
would cost as you drag the lines.</sub>

- **Switch in one command:** `imr profile use save-money`. Settings are read again within two seconds;
  no restart.
- **Make your own:** choose **Custom…** in `imr setup` (or `imr profile new`), shape the tiers with
  the arrow keys while the cost and five sample prompts update, and name it.
- **Share it:** `imr profile share NAME` prints a code; `imr profile import CODE` turns it back into
  the same profile on another computer.
- **Rules for what you already know:** `imr rules add 'migration|schema change' --min opus`, or
  `imr rules add '^/quick\b' --model haiku`.
- **Per project, for a team:** `.intelligent-model-router.json` in a repository applies to everyone
  who works in it once it is committed, so a team can agree that security prompts in this codebase
  always go to Opus.
- **New models on their own:** when Anthropic releases a newer Opus, Sonnet, Haiku or Fable, imr picks
  it up.

Every setting, and the order they apply in, is in [Settings](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CONFIG.md).

## Made for long sessions

Routing each prompt on its own would break a coding session. imr knows it is in one.

- **A task never changes model halfway.** Each prompt you type is routed; the rest of that task (tool
  calls and their results, a compaction, a retry) stays on the same model.
- **Short follow-ups keep the task's level.** "continue" or "now add tests" are not scored as trivial
  on their own.
- **The prompt cache decides when to step down.** A conversation is cached for the model it is on, and
  a weaker model would read it all again at full price, so imr moves down only when that pays. Moving
  up is immediate.
- **`/clear` starts a new task.** Nothing is cached any more, so the next prompt goes straight to its
  own model.
- **If a model is busy or not in your plan, the next one answers.** A plan without Fable sends its
  prompts to Opus, and imr stops trying Fable for an hour. The status bar says `opus (fable busy)` or
  `opus (fable unavailable)`.
- **If routing fails for any reason, the request goes on unchanged,** so Claude Code keeps working.
- **What it leaves alone:** subagents (Claude Code or the agent's own file picks their model),
  Claude Code's background calls such as titles, and token counting.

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
`imr pin opus`, a rule or a setting per type covers the cases you know about.
[The roadmap](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/ROADMAP.md#known-limits) lists the other limits: English only, and a long prompt is
read as its first and last 512 tokens.

## How it compares

Read from each project's own page in December 2026; the notes are in
[the library idea](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/LIBRARY-IDEA.md#what-exists-today). If one of them is out of date, an issue
saying so is welcome.

| | imr | Choosing by hand (`/model`) | claude-code-router | RouteLLM | OpenRouter Auto, Not Diamond |
|---|---|---|---|---|---|
| How it decides | **A trained model reads each prompt: a type and a difficulty** | You, when you remember | Rules you write: background tasks, long context, "think" mode, web search | A learned strong-or-weak choice, trained on Chatbot Arena preferences | A trained router picks among models |
| Models it chooses among | **Four tiers, Haiku to Fable, or any you name** | Any | Any your rules name | Two: strong or weak | Theirs |
| Where your prompt is read | **On your machine** | Not read | On your machine | On your machine | On their servers |
| Follow-ups and the prompt cache | **A task keeps its model; it steps down only when the cache says it pays** | A switch mid-conversation reads it all again at full price | Not described on its page | Not described on its page | Not described on its page |
| Says why | **`imr why`, the status bar, `imr route -v`** | | Not described on its page | Not described on its page | Not described on its page |
| A trial that changes nothing | **Shadow mode, with what it would have saved** | | Not described on its page | Not described on its page | Not described on its page |
| Published checks against real difficulty | **Yes, against prompt length and random, in the [model report](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/MODEL-REPORT.md)** | | | | |
| Price | **Free, Apache-2.0** | Free | Open source | Open source | Not Diamond is paid |

Copilot "Auto" and Cursor "Auto" pick a model inside their own products, with no say in the matter
and no view of why.

## How it works

1. **You type a prompt.** `imr claude` points that Claude Code at a small proxy on `127.0.0.1:4747`.
   Only that Claude Code uses it; a `claude` started some other way does not.
2. **IMR-MODEL reads it.** The scoring model, built on ModernBERT-large with laya, gives the prompt a
   type and a score. It loads on the first prompt (a few seconds), then scores in well under a tenth
   of a second on a recent Mac GPU, and lets go of its memory after 15 quiet minutes.
3. **Your settings place it.** The profile's lines, your rules, your settings per type, a pin, and
   whether stepping down pays for this conversation's cache.
4. **One line changes.** The request goes on to the API you already use with the chosen model and the
   effort Claude Code would send to it. Your messages, system prompt and tools are never touched.

There are three modes: `proxy` (the default, as above), `shadow` (the proxy changes nothing and logs
what it would have done) and `launcher` (no proxy: the first prompt picks the model for the whole
session). [Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md#modes) has the details.

### Scorers

| `scorer` | What scores each prompt | Sent anywhere? | Cost |
|---|---|---|---|
| `local` (default) | IMR-MODEL, on your machine | No | Free; a one-time 840 MB download |
| `jev` | jev, TypeSafe's API; key in `TYPESAFE_API_KEY` | Each prompt, to TypeSafe | $0.042 per million tokens |
| `decisions` | OpenAI's Decisions API with gpt-6-luna; key in `OPENAI_API_KEY` | Each prompt, to OpenAI | $0.10 per million tokens |

Change it with `imr setup` or `imr config set scorer jev`. A key typed into `imr setup` is kept in
`keys.env` next to your settings, readable by you alone; a key in the environment comes first. Both
APIs are asked for the type and the complexity in one request. Their complexity is the expected band
(0, 0.25, 0.5, 0.75 or 1, weighted by their probabilities), not spread evenly the way IMR-MODEL's is,
so the profiles' lines may split your prompts differently. If the API cannot answer (no key, no
credit, a timeout), the prompt goes to your `default_model` and `imr doctor` says why.

## What imr can and cannot do on your machine

- **With IMR-MODEL, it reads your prompts on your machine only.** The scoring model runs locally. No
  prompt is sent anywhere to be scored, and there is no telemetry. If you choose jev or the Decisions
  API as your scorer, each prompt is sent to that company to be scored.
- **The proxies listen on 127.0.0.1 only** and refuse requests from web pages.
- **Your key or sign-in passes through** to the API you already use. imr never stores or logs it.
- **The decision log is off until you turn it on,** and keeps scores and reasons, not your prompts,
  unless you ask it to.
- **It uses the network for three things only:** the API your requests were going to anyway, the
  model download from Hugging Face (once, about 840 MB), and `imr models update` when you run it.
  A fourth only if you choose it: the jev or Decisions API scorer.
- **It changes nothing outside its own files without asking.** `imr uninstall-hooks` takes out the
  status line and the shell alias setup added, and nothing else.
- **It does not route Bedrock or Vertex.** `imr route "…"` still tells you which model a prompt needs.

To report a security problem privately, see [SECURITY.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/SECURITY.md).

## Use it with

| | |
|---|---|
| **Claude Code** | `imr claude`. The proxy, shadow mode, the status line, `imr why`, `imr pin`, `imr report`: [Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md). Change routing in plain words with [the plugin](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/integrations/claude-code/README.md). |
| **OpenAI Codex** | `imr codex`, with a ChatGPT plan or an API key: Luna, Terra, Sol or Astra for each prompt. New, and not yet run with the real Codex: [Codex and Antigravity](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CODEX-ANTIGRAVITY.md#codex). |
| **Google Antigravity** | `imr antigravity`, with a Gemini API key: Flash-Lite, Helium, Neon or Carbon for each prompt. New, and not yet run with the real Antigravity: [Codex and Antigravity](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CODEX-ANTIGRAVITY.md#antigravity). |
| **Tools that speak the OpenAI API** | The tool asks for the model `imr`; each prompt goes to that level's model, imr's choice or yours: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#tools-that-speak-the-openai-api). |
| **Hermes, Pi, OpenCode, aider** | A setup for each, written from that tool's own docs: [the guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md). |
| **Local models** | Easy prompts to a model on your machine, hard ones to Claude, or local only: [the guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md#claude-code-with-a-local-model). |
| **Command-line tools** | `imr run "…"` routes the prompt and starts the tool with that model: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#tools-that-take-a-model-on-the-command-line). |
| **Any language** | `imr serve` answers `POST /route` on 127.0.0.1 with the model and why: [other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md#any-language-imr-serve). |
| **Python** | `Router`, below. |

## Use it as a library

Everything the command line does is in the package, as a typed Python library.

```python
from intelligent_model_router import Router

router = Router()
route = router.route("add a retry to the uploader")
print(route.model, route.score, route.type)  # sonnet 0.2303 backend_logic
print(route.reason)
```

Settings in code, several prompts at once, a whole conversation and the scoring model on its own are
in [the guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md#the-python-library).

## Develop

```sh
./setup.sh --dev           # a project-local .venv with the library, the training code and the test tools
sh scripts/check.sh        # every lint and test suite, in order
```

`scripts/check.sh` runs ruff and the tests for the library, the training code and the scripts, and
checks that the website links only to files that exist and breaks none of its own CSP. The latest
full run passed 990 library tests and 643 training tests.

<details>
<summary><b>Project structure</b></summary>

```
python/          the library and the imr command: router, scoring engine, proxies, settings page
training/        the dataset, labelling by two judges, training on laya, evaluation, publishing
integrations/    the Claude Code plugin: tools, a skill and three subagents
website/         the landing page
docs/            the user docs, the reports, the brief and the decisions
scripts/         the checks and the docs generator
```

</details>

How the model was made: the [dataset](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/DATASET-REPORT.md), the [labels](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/LABEL-REPORT.md) and
the [model](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/MODEL-REPORT.md).

## FAQ

<details>
<summary><b>Will my answers get worse?</b></summary>

Hard prompts still go to the strong models; only the ones a smaller model does as well move down. If
you want to see before you trust it, set `imr config set mode shadow`: nothing changes, and
`imr report` shows where each prompt would have gone and what that would have saved. `imr pin opus`
puts everything on one model whenever you want it.

</details>

<details>
<summary><b>Does it work with a Claude subscription, or only with an API key?</b></summary>

Both. Your sign-in passes through unchanged and imr never stores it. If your plan does not include a
model, its prompts go to the next one down.

</details>

<details>
<summary><b>Does it send my prompts anywhere?</b></summary>

No. The scoring model runs on your machine. Your requests go to the API they were going to anyway,
with only the model changed.

</details>

<details>
<summary><b>Does it slow me down?</b></summary>

The first prompt waits a few seconds while the model loads. After that a prompt is scored in well
under a tenth of a second on a recent Mac GPU. The model takes about 2.5 GB of memory while loaded
and lets go of it after 15 quiet minutes.

</details>

<details>
<summary><b>Does switching models break the prompt cache?</b></summary>

Not needlessly. A task keeps its model to the end, and a conversation steps down to a cheaper model
only when the saving is larger than reading the conversation again at full price.

</details>

<details>
<summary><b>Can I use it without Claude?</b></summary>

Yes. `imr codex` routes OpenAI Codex across the GPT models, and `imr antigravity` routes Google Antigravity
across the Gemini models: [Codex and Antigravity](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CODEX-ANTIGRAVITY.md). Any other tool that speaks the
OpenAI API asks for the model `imr`, and you can say which model each level means: OpenAI's, another
provider's or one on your own machine. [The guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md) has a setup for Hermes, Pi, OpenCode,
aider and local models.

</details>

<details>
<summary><b>What does it cost?</b></summary>

Nothing. imr is free and open source under Apache-2.0, the scoring model too. You pay your API
provider as before, just less.

</details>

<details>
<summary><b>How do I undo it?</b></summary>

```sh
imr uninstall-hooks        # takes out the status line and the alias setup added; nothing else
pip uninstall intelligent-model-router
```

Your settings, the log and the downloaded model stay until you delete them; `imr config path` says
where they are.

</details>

## More

- [The website](https://sherwinvishesh.github.io/Intelligent-Model-Router/): an overview, and
  [the docs](https://sherwinvishesh.github.io/Intelligent-Model-Router/docs/), every page below in one
  place.
- [IMR-MODEL on Hugging Face](https://huggingface.co/sherwinvishesh/intelligent-model-router-engine):
  the scoring model, its card and its test results.
- [The dataset on Hugging Face](https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset):
  33,410 prompts with both judges' labels.
- [Claude Code](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLAUDE-CODE.md): start, what you see, modes, the proxy, troubleshooting.
- [Settings](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CONFIG.md): profiles, tiers, types, rules, fallbacks, every setting and environment
  variable.
- [Commands](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/CLI.md): every `imr` command and option.
- [Prompt types](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/TYPES.md): the 24 types and how to use them.
- [Other tools](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/OTHER-TOOLS.md): OpenAI-style tools, command-line tools, any language, Python.
- [The guide](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/GUIDE.md): every agent (Codex, Hermes, Pi, aider, OpenCode), local models, the
  library, the model on its own, and changing imr.
- [Roadmap](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/docs/ROADMAP.md): what 0.1 does and does not do, and the known limits.

## Contributing

Bug reports, ideas and pull requests are welcome. [CONTRIBUTING.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/CONTRIBUTING.md) says how to set up
and run the checks, and [CHANGELOG.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/CHANGELOG.md) what changed in each release. Everyone taking part
follows the [code of conduct](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/CODE_OF_CONDUCT.md). To report a security problem privately, see
[SECURITY.md](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/SECURITY.md).

## License

The code and the scoring model are both Apache-2.0 ([LICENSE](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/LICENSE), [NOTICE](https://github.com/sherwinvishesh/Intelligent-Model-Router/blob/main/NOTICE)); the model is
published on [Hugging Face](https://huggingface.co/sherwinvishesh/intelligent-model-router-engine). The
[dataset](https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset) is
CC BY-SA 4.0, and each row keeps its source's licence and credit.

<div align="center">
<br>

Made with ❤️ by **[Sherwin Vishesh Jathanna](https://github.com/sherwinvishesh)**

Copyright © 2026 Sherwin Vishesh Jathanna

</div>
