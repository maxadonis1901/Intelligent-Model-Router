# The imr guide: every agent, local models, the library, the model, and changing it

This page brings everything together. It covers each coding agent imr can sit in front of, local
models, the Python library, the model on its own, and how to change imr for your own needs.

The shorter pages go deeper on single topics: [Claude Code](CLAUDE-CODE.md),
[Codex and Antigravity](CODEX-ANTIGRAVITY.md), [other tools](OTHER-TOOLS.md), [settings](CONFIG.md), [commands](CLI.md).

**What "tested" means here.** Claude Code with Claude, the OpenAI-style proxy, `imr run`, `imr serve`
and the Python library are covered by imr's own tests and were run by hand. `imr codex` and
`imr antigravity` are covered by tests against stand-ins for those tools, not the real ones. The setups for
Hermes, Pi, aider, OpenCode, local model servers and LiteLLM are written from those tools' own docs
(read December 2026). They are marked **Untested** and have not been run against imr yet. They should
work, but each tool changes its config format often. If one does not work, check that tool's current
docs, and please open an issue so the setup here can be fixed.

## Contents

- [Which way in](#which-way-in)
- [Claude Code with Claude](#claude-code-with-claude)
- [Claude Code with a local model](#claude-code-with-a-local-model)
- [Local and Claude models in one session](#local-and-claude-models-in-one-session)
- [Agents that speak the OpenAI API](#agents-that-speak-the-openai-api)
  - [Codex](#codex)
  - [Hermes](#hermes)
  - [Pi](#pi)
  - [aider](#aider)
  - [OpenCode](#opencode)
  - [Your own code](#your-own-code-with-the-openai-sdk)
- [Antigravity](#antigravity)
- [One prompt per run: `imr run`](#one-prompt-per-run-imr-run)
- [Any language: `imr serve`](#any-language-imr-serve)
- [The Python library](#the-python-library)
- [The model on its own](#the-model-on-its-own)
- [Changing imr](#changing-imr)

## Which way in

| You use | How | What is routed | Tested |
|---|---|---|---|
| Claude Code with Claude | `imr claude` | every prompt you type | yes |
| Claude Code with a local model | `imr claude`, with `proxy.upstream` set to your local server | every prompt you type | Untested |
| Codex | `imr codex`, or `imr connect codex` for its app | every prompt you type | with a stand-in; the real Codex: Untested |
| Antigravity | `imr antigravity`, or `imr connect antigravity` for its app | every prompt you type | with a stand-in; the real Antigravity: Untested |
| Hermes, Pi, aider, OpenCode | the agent's API address set to `http://127.0.0.1:4747/openai/v1`, with the model `imr` | every prompt you type | the proxy: yes; each agent's config: Untested |
| Your own program, OpenAI SDK | `base_url` set to the address above, `model="imr"` | every request | yes |
| A tool that takes `--model` | `imr run "…"` | one prompt per run | yes |
| Another language, decision only | `imr serve`, then `POST /route` | nothing is sent; you get the model and why | yes |
| Python, decision only | `from intelligent_model_router import Router` | nothing is sent; you get the model and why | yes |
| The model only, no imr | `laya.load(...)` on the Hugging Face files | nothing; you get a type and a complexity | yes |

Three proxies listen on the same port, 127.0.0.1:4747:

- The **Claude proxy** at `/` speaks Anthropic's Messages API. Claude Code uses it.
- The **OpenAI-style proxy** at `/openai/v1` speaks Chat Completions and Responses. Codex and most
  other agents use it.
- The **Gemini-style proxy** at `/v1beta` speaks Google's Gemini API. Antigravity uses it.

Each side passes your requests to exactly one address, its upstream:

- `proxy.upstream` for the Claude side, default `https://api.anthropic.com`;
- `proxy.openai.upstream` for the OpenAI side, default `https://api.openai.com/v1`;
- `proxy.gemini.upstream` for the Gemini side, default `https://generativelanguage.googleapis.com`.

Codex signed in with ChatGPT goes to ChatGPT's own Codex address, through a path of its own.

## Claude Code with Claude

This is the main way imr is used, and it is fully tested.

```sh
pip install intelligent-model-router
imr setup          # a profile, the status line, the model download (about 840 MB, once)
imr claude         # Claude Code, routed
```

Every prompt you type is scored on your machine and sent to Haiku, Sonnet, Opus or Fable depending on
how hard it is. The rest of that task (tool calls, their results) stays on the same model, so the
prompt cache stays warm. Your sign-in (a subscription or an API key) is used as it is. Everything
else is in [Claude Code](CLAUDE-CODE.md): what you see, `imr why`, `imr pin`, shadow mode, and
troubleshooting.

To change which model answers what, see [Changing imr](#changing-imr) below. The quickest change is
`imr profile use save-money`, or `imr tiers set 'haiku 40%, sonnet 45%, opus 15%'`.

## Claude Code with a local model

**Untested.** The pieces are tested on their own: custom model names, routing to them, and a
different `proxy.upstream`. The full path through a local server has not been run yet.

Several local servers now answer Anthropic's Messages API, the format Claude Code speaks:

| Server | Address to use as the upstream | Notes, from its docs |
|---|---|---|
| Ollama 0.14 or newer | `http://localhost:11434` | Any token works. Use a model that can call tools. Raise `OLLAMA_CONTEXT_LENGTH`: Claude Code sends long prompts. |
| LM Studio | `http://localhost:1234` | Serves `/v1/messages`. |
| Docker Model Runner | `http://localhost:12434` | Check its docs for the Anthropic-format path. |

Claude Code then talks to imr, and imr talks to the local server. Each prompt goes to the local model
that its tier names.

### 1. Name your local models

Names such as `haiku` and `opus` mean Claude models. Add your own names for the local models, using the
model id the server knows:

```sh
imr config set models.small '{"id": "qwen3-coder:30b", "context": 131072, "price": {"input": 0, "output": 0}}'
imr config set models.big   '{"id": "qwen3-coder:480b", "context": 262144, "price": {"input": 0, "output": 0}}'
imr models                  # both are listed with their ids
```

- `context` lets imr move a long conversation to a model that can hold it.
- A price of 0 tells the cost figures that these models are free.
- Any id the server accepts works. imr sends it exactly as written.

### 2. Route to them, and only to them

The built-in profiles name Claude models in four places: the tiers, the default model, the security
setting and the fallbacks. Change all four, or some prompts will ask your local server for a Claude
model it does not have:

```sh
imr tiers set 'small 60%, big 40%'      # the easiest 60% to small, the rest to big
imr config set default_model small      # used when imr cannot score a prompt
imr types off security                  # the profile sends security prompts to sonnet or higher
imr fallback off fable                  # the profile's only fallback is fable -> opus
imr fallback set big small              # optional: if big is busy, use small
imr route "rename this variable"        # check: names small, and its id
```

You can do the same in one step with a profile file of your own (see [Profiles](#profiles)).

### 3. Point the proxy at the server and start Claude Code

```sh
imr config set proxy.upstream http://localhost:11434
imr proxy restart                        # the upstream is read when the proxy starts
ANTHROPIC_AUTH_TOKEN=local imr claude    # any token; a local server ignores it
```

If `ANTHROPIC_BASE_URL` is already set in your shell (to Ollama, for example), `imr claude` stops and
tells you to make that address the upstream instead. That way your requests never quietly go
somewhere you did not expect.

### What still asks for a Claude model

imr leaves some requests unchanged: Claude Code's background calls (titles and the like), and
subagents whose model is set in their own file. With a local server as the upstream, those ask the
server for a Claude model id and fail. Claude Code's own settings can rename those models, and imr
passes the new names on unchanged:

```sh
export ANTHROPIC_DEFAULT_HAIKU_MODEL=qwen3-coder:30b     # Claude Code's background calls use this
export ANTHROPIC_DEFAULT_SONNET_MODEL=qwen3-coder:480b
export ANTHROPIC_DEFAULT_OPUS_MODEL=qwen3-coder:480b
```

These are Claude Code settings, not imr settings. Check Claude Code's docs for the current names.

### Things to know

- A local model is usually much weaker at agentic work than Claude. Shadow mode
  (`imr config set mode shadow`) shows where prompts would go before anything changes.
- Your Claude sign-in token is sent to the upstream like any other request header. With a local
  server, it stays on your machine. Still, use a plain token (`ANTHROPIC_AUTH_TOKEN=local`) rather
  than your Claude login.
- `imr report` counts these prompts. With price 0, it shows them as free.

## Local and Claude models in one session

**Not built into imr.** Each proxy has one upstream, so one Claude Code session can reach either
Anthropic or your local server, not both.

The workaround is a gateway that knows both and picks by model id. **LiteLLM** does this, and it
answers the Anthropic format. imr picks the model id and LiteLLM sends each id to the right place.
**Untested.**

1. Run LiteLLM with a config that maps each id to its backend. Claude ids go to Anthropic with your
   key; the local ids go to Ollama. See LiteLLM's docs on its proxy and its `/v1/messages` endpoint.
2. Point imr at it, and name the local model alongside the Claude ones:

```sh
imr config set proxy.upstream http://localhost:4000      # LiteLLM's address
imr config set models.local '{"id": "qwen3-coder:30b", "context": 131072, "price": {"input": 0, "output": 0}}'
imr tiers set 'local 40%, sonnet 40%, opus 20%'
imr proxy restart
imr claude
```

Easy prompts then go to the local model, and the rest to Claude. The same works on the OpenAI side,
with `proxy.openai.upstream` set to the gateway.

Things to know:

- **Moving between a local model and Claude mid-conversation costs the prompt cache.** imr already
  holds back from stepping down when that would cost more. A free local model always looks cheaper,
  though, so expect more switches. `imr config set session.step_down never` keeps a conversation on
  the stronger model once it gets there.
- **Thinking blocks from Claude cannot be read by a local model.** Whether LiteLLM strips them is up
  to LiteLLM. If a switch fails with an error about thinking, set `session.step_down never`.

## Agents that speak the OpenAI API

These agents all use the same OpenAI-style proxy. Three steps, once:

```sh
# 1. Check the models imr may choose from, and change any of them.
imr openai              # the address, each level's model and price, whether the proxy runs
imr openai models fable=gpt-6.2-sol     # for example: no Astra, let Sol take the hardest prompts

# 2. Start the proxy (imr claude, imr openai run and imr openai env also start it).
imr proxy start

# 3. Point the agent at http://127.0.0.1:4747/openai/v1 and tell it to use the model "imr".
```

At OpenAI's own API every level has a model already. At any other API, name the ids it uses.
The full behaviour is in [other tools](OTHER-TOOLS.md#tools-that-speak-the-openai-api): what is
routed, your key, and errors.

- **Your key passes through.** The agent sends its key as usual (for example `OPENAI_API_KEY`). imr
  hands it to the upstream and never stores or logs it.
- **Only the model `imr` is routed.** Cheap calls the agent makes on its own, with a real model id,
  go where it sends them.
- **A local OpenAI-style server works the same way.** Run
  `imr openai upstream http://localhost:11434/v1`, then `imr proxy restart`, and name local ids as the
  levels: `imr openai models haiku=qwen3-coder:30b opus=qwen3-coder:480b`.

### Codex

```sh
imr codex               # Codex, routed, with your ChatGPT plan or your API key
imr connect codex       # for the Codex app, the IDE extension and plain codex
```

Tested with a stand-in for Codex, not the real one. The models, the prices, how to undo it and what is not
proven yet are in [Codex and Antigravity](CODEX-ANTIGRAVITY.md#codex).

### Hermes

**Untested.** In `~/.hermes/config.yaml`:

```yaml
model:
  provider: custom
  base_url: http://127.0.0.1:4747/openai/v1
  default: imr
  key_env: OPENAI_API_KEY
```

Put the key itself in `~/.hermes/.env` (`OPENAI_API_KEY=...`), not in the YAML. `hermes model` can
also pick "Custom Endpoint" for you. Hermes versions before the fix for its issue #12146 (June 2026)
sent `custom` providers to OpenRouter instead. Run `hermes update` first.

### Pi

**Untested.** In `~/.pi/agent/models.json`:

```json
{
  "providers": {
    "imr": {
      "baseUrl": "http://127.0.0.1:4747/openai/v1",
      "api": "openai-completions",
      "apiKey": "$OPENAI_API_KEY",
      "models": [{ "id": "imr" }]
    }
  }
}
```

Then choose the model `imr` from the provider `imr` in Pi. `apiKey` takes `$NAME` for an environment
variable. Pi's docs list more model fields (`contextWindow`, `maxTokens`, `cost`); add them if Pi asks.

Pi can also send its built-in Anthropic provider through imr's Claude proxy instead:
`{"providers": {"anthropic": {"baseUrl": "http://127.0.0.1:4747"}}}`. Pi's docs do not say whether it
adds `/v1` to the address, so try both `http://127.0.0.1:4747` and `http://127.0.0.1:4747/v1`.

### aider

**Untested** against a live aider. The command `imr openai run` uses is tested.

```sh
imr openai run aider --model openai/imr
```

Or by hand:

```sh
export OPENAI_API_BASE=http://127.0.0.1:4747/openai/v1
export OPENAI_API_KEY=sk-...          # your real key; it goes on to the upstream
aider --model openai/imr
```

aider's "weak model" (commit messages, summaries) keeps its own id and is not routed.

### OpenCode

**Untested.** In `opencode.json`. This is OpenCode's current provider format as its docs show it:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "model": "imr/imr",
  "providers": {
    "imr": {
      "env": ["OPENAI_API_KEY"],
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://127.0.0.1:4747/openai/v1" },
      "models": { "imr": { "modelID": "imr" } }
    }
  }
}
```

Older OpenCode versions used `provider` (singular), `"npm": "@ai-sdk/openai-compatible"` and
`"options": {"baseURL": ...}`. If yours rejects the shape above, use that one.

### Your own code with the OpenAI SDK

Tested.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:4747/openai/v1")   # the key comes from OPENAI_API_KEY
reply = client.chat.completions.create(model="imr", messages=[{"role": "user", "content": "…"}])
print(reply.model)    # the model that answered
```

The reply's `x-imr-model` header names the level imr chose.

## Antigravity

```sh
export GEMINI_API_KEY=...       # a gateway needs a key; the Google sign-in cannot be used with one
imr antigravity                 # agy, routed across the Gemini models
imr connect antigravity         # for the desktop app
```

It is billed per token to that key, not to a Google AI plan. Tested with a stand-in for Antigravity, not
the real one. The rest is in [Codex and Antigravity](CODEX-ANTIGRAVITY.md#antigravity).

## One prompt per run: `imr run`

For a tool that takes a model on its command line. Tested.

```sh
imr config set command 'aider --model {model} --message {prompt}'
imr config set target command
imr run "add a test for the parser"
imr run --dry-run "…"                 # print the command instead of running it
```

`{model}` becomes the chosen model's id, and `{prompt}` becomes the prompt, as one argument that no
shell reads. Without `{prompt}`, the prompt goes to the tool's standard input. Each run sends one
prompt. A conversation is not followed.

## Any language: `imr serve`

Tested.

```sh
imr serve       # http://127.0.0.1:4748, this machine only
curl -s http://127.0.0.1:4748/route -d '{"prompt": "rename this variable"}'
```

The answer is JSON with the model, its id, the level, the type, the score and the reason, the same
fields as `imr route --json`. `POST /score` gives the scores only, and `GET /health` says whether it
is up. Nothing is sent anywhere. Your program calls whichever model the answer
names.

## The Python library

Tested. `pip install intelligent-model-router`, then:

```python
from intelligent_model_router import Router

router = Router()                        # your settings files and IMR_* variables, like the CLI
route = router.route("add a retry to the uploader")
print(route.model, route.model_id)        # sonnet claude-sonnet-5-5
print(route.score, route.level, route.type)
print(route.reason)
```

### Settings in code

Pass settings to use them instead of your files. They take the same shape as a settings file:

```python
router = Router({
    "models": {
        "small": {"id": "qwen3-coder:30b", "context": 131072},
        "big": {"id": "claude-opus-5-5"},
    },
    "tiers": [{"model": "small", "share": 0.6}, {"model": "big", "share": 0.4}],
    "rules": [{"match": "migration", "min_model": "big"}],
    "types": {"security": {"model": "big"}},
})
router.route("write a schema migration").model     # big, by the rule
```

`Router(settings, use_files=True)` uses both, with your files and the environment on top.

### What a route holds

| Field | Meaning |
|---|---|
| `model`, `model_id` | the short name and the id to send to the API |
| `effort` | the reasoning effort for that model, when one is set |
| `score`, `level` | the complexity from 0 to 1, and its band (trivial to expert) |
| `type`, `type_confidence` | one of the [24 types](TYPES.md), and how sure the model is |
| `complexity_confidence`, `unsure` | how sure the model is of the level; whether that moved the prompt |
| `reason`, `decided_by`, `steps` | the decision in words, the stage that made it, and every step |
| `rule`, `followup`, `kept`, `pinned`, `fell_back_from`, `cut` | what else played a part |
| `error` | why the scorer could not run (with `fail_open=True` only) |

`route.as_dict()` gives all of it as JSON-ready data.

### More than one prompt

```python
routes = router.route_many(["fix the typo", "design a sharded queue"])    # scored in batches
scores = router.score_many(["fix the typo"])     # the scores only: type, complexity, band
```

### A conversation

A session keeps a task's level across short follow-ups, and steps down only when that pays for the
prompt cache:

```python
chat = router.session()
chat.route("fix the race in the worker pool").model     # opus, say
chat.route("continue").model                           # still opus: a follow-up keeps the level
chat.observe(reply.usage, model=route.model)           # optional: the real token counts, for the cache maths
chat.pin("sonnet"); chat.unpin(); chat.clear()
```

### Options worth knowing

- `Router(fail_open=True)`: when the model cannot run, use the default model instead of raising.
- `Router(unavailable=["fable"])`: models this account cannot use. `router.mark_unavailable("opus")`
  does the same later.
- `router.route(text, context_tokens=180_000)`: make sure the model can hold a long conversation.
- `router.route(text, pin="opus")`: one prompt to one model, with the decision still logged.
- `Router(log=True)`: write the decision log even if the settings do not.
- `router.warm_up()` loads the model now. `router.unload()` frees its memory.
- `IMR_ENGINE=fake` runs a tiny stand-in scorer with no download, for tests.

## The model on its own

The model is on Hugging Face. It is a ModernBERT-large model fine-tuned with the `laya` library. You
can use it without imr:

```sh
pip install laya==0.5.4 huggingface_hub numpy
```

```python
import json, laya, numpy as np
from huggingface_hub import snapshot_download

path = snapshot_download("sherwinvishesh/intelligent-model-router-engine")
agent = laya.load(path)
questions = json.load(open(f"{path}/questions.json"))
stretch = json.load(open(f"{path}/output_map.json"))

out = agent.predict("Fix the race condition in this Go worker pool", questions)
kind = out["answers"]["type"]["choice"]
kind_confidence = out["answers"]["type"]["answer_confidence"]
raw = out["answers"]["complexity"]["score"] / 4                     # five levels, 0 to 4
complexity = float(np.interp(raw, stretch["raw"], stretch["flat"]))   # 0 to 1, evenly spread
```

- **Always apply `output_map.json`.** It spreads the scores evenly without changing their order, so a
  score of 0.8 means "harder than about 80% of a balanced mix of prompts".
- `agent.predict_batch(texts, questions, batch_size=32)` scores many at once.
- **Long prompts.** The model reads 512 tokens. imr keeps the start and the end of a longer prompt, as
  in training (`truncation.json` in the model folder; the code is
  `python/src/intelligent_model_router/engine/truncate.py`).
- **Easier: the library's engine,** which does all of the above:

```python
from intelligent_model_router.engine.laya_engine import LayaEngine
engine = LayaEngine(path)               # device: auto (NVIDIA GPU, Mac GPU, then CPU)
engine.score("Fix the race condition in this Go worker pool")
# Score(type='debugging', complexity=…, band='hard', cut=False, …)
```

How the model was made and how well it does: [model report](MODEL-REPORT.md),
[label report](LABEL-REPORT.md), [dataset report](DATASET-REPORT.md).

## Changing imr

From the least work to the most.

### Settings

Everything in [settings](CONFIG.md) can be set with `imr config set`, in a file, or with an `IMR_*`
variable. The ones people change most:

| To | Run |
|---|---|
| Spend less, or get more quality | `imr profile use save-money` (or `best-quality`, `max-savings`) |
| Move the lines | `imr tiers set 'haiku 30%, sonnet 50%, opus 20%'` |
| Send a kind of prompt somewhere fixed | `imr types set security --min opus`, `imr types set conversation haiku` |
| Match words in the prompt | `imr rules add 'migration\|schema change' --min opus` |
| Say what to try when a model is busy | `imr fallback set opus sonnet` |
| Add a model, local or any other | `imr config set models.NAME '{"id": "…"}'` |
| Settings for one project only | add `--project` to the command; it writes `.intelligent-model-router.json` at the top of the repository |

A running proxy reads changed settings within two seconds. No restart is needed, except for the
upstream addresses.

### Profiles

A profile is a short text file you can edit, copy and share. Make one in a full-screen editor with
`imr profile new`. Or write it by hand in the `profiles` folder (`imr profile list` prints where):

```text
name: local-first
label: Local first
about: small 60% · big 40%, all on this machine
tiers: small 60%, big 40%
default: small
unsure: escalate
```

`imr profile use local-first` switches to it. `imr profile share local-first` prints a code that
another computer can import with `imr profile import`. The format is in
[your own profiles](CONFIG.md#your-own-profiles).

### Your own scorer

`Router` takes any object with the scorer's four members (`device`, `score`, `score_many`,
`warm_up`). All of imr's routing then works on your scores: tiers, types, rules, sessions, fallbacks
and the log.

```python
from intelligent_model_router import Router, Score
from intelligent_model_router.engine import band_for

class MyScorer:
    device = "cpu"

    def score(self, text):
        return self.score_many([text])[0]

    def score_many(self, texts, batch_size=32):
        out = []
        for text in texts:
            c = my_complexity(text)        # yours: from 0 to 1
            out.append(Score(type="other", type_confidence=0.0, complexity=c, complexity_raw=c,
                             band=band_for(c)))
        return out

    def warm_up(self):
        pass

router = Router(engine=MyScorer())
```

Keep `complexity` spread evenly from 0 to 1 over the prompts you care about, since the tier shares
assume that. If your scores bunch up, stretch them the way `output_map.json` does: put each score at
its position among a sample of prompts.

### Your own model

To use a model you trained yourself (for example, fine-tuned on your own labels with the code in
`training/`):

```sh
imr config set model_source.path /path/to/your/model/final   # a folder like the Hugging Face one
imr route "…"                                                # uses it, with no download
```

The folder needs the same files as the published model: `model.safetensors`, `rl_agent_config.json`,
`questions.json`, `truncation.json`, `output_map.json`, `tokenizer/tokenizer.json` and
`encoder/config.json` (the list is `REQUIRED` in `engine/source.py`). Its types must be the 24 imr
knows, or imr refuses it and says why. The [runbook](RUNBOOK.md) describes the full path: dataset,
labels, training, evaluation, publishing.

### Changing the code

Fork the repository, run `./setup.sh --dev`, and keep `sh scripts/check.sh` passing
([contributing](../CONTRIBUTING.md)). Where things live, in `python/src/intelligent_model_router/`:

| To change | Look in |
|---|---|
| How a model is picked: the order of rules, types, tiers, unsure, fallbacks | `policy.py` (`Policy.decide`) |
| Follow-ups, step-down and cache maths in a conversation | `session.py` |
| What a route holds, and the decision log | `router.py`, `log.py` |
| Settings, layers, the environment and checks | `config.py`, `data/config.schema.json`, `data/defaults.json` |
| The built-in profiles | `data/profiles.json` |
| The model list, prices and ids | `data/models.json`, `models.py` |
| How the model is downloaded and run | `engine/source.py`, `engine/laya_engine.py`, `engine/output_map.py`, `engine/truncate.py` |
| The Claude proxy | `proxy/anthropic.py`, `proxy/server.py`, `proxy/upstream.py`, `proxy/stream.py` |
| The OpenAI-style proxy | `proxy/openai.py`, `proxy/openai_routing.py` |
| Fallbacks during a request | `proxy/fallback.py` |
| The commands | `cli/` (one file per group of commands) |
| `imr serve` and the MCP server | `cli/serve.py`, `localserver.py`, `mcp.py` |

Some parts of the docs are generated from those data files (the settings table, the model list, the
profiles). After changing one, run `.venv/bin/python scripts/gen_docs.py`. A test fails if you forget.

Useful while working on it:

```sh
IMR_ENGINE=fake imr route "…"          # no model download; a stand-in scorer
IMR_CONFIG_HOME=/tmp/imr-cfg imr …     # a settings folder of its own, so yours are left alone
cd python && IMR_SKIP_MODEL_TESTS=1 ../.venv/bin/python -m pytest -q
```

For a change in how prompts are routed, please open an issue first, so we can agree on it before you
spend time on code.
