# Using imr with other tools

imr was built for Claude Code, but the router is not tied to it. **OpenAI Codex and Google Antigravity have
commands of their own, `imr codex` and `imr antigravity`:** see [Codex and Antigravity](CODEX-ANTIGRAVITY.md).
For everything else there are four ways in, from least to most work:

| Your tool | Use | It routes |
|---|---|---|
| Talks to the OpenAI API (the OpenAI SDKs, aider, most agent frameworks, local-model front ends) | the OpenAI-style proxy, below | every prompt, the whole conversation |
| Takes a model on its command line | `imr run` with a command template | one prompt per run |
| Written in another language, and you want the decision only | `imr serve` | nothing is sent; you get the model and why |
| Python | `from intelligent_model_router import Router` | nothing is sent; you get the model and why |

Setups for named agents (Hermes, Pi, aider, OpenCode) and for local models are in [the guide](GUIDE.md).

## Tools that speak the OpenAI API

The proxy that routes Claude Code also answers the OpenAI API at `http://127.0.0.1:4747/openai/v1`. A
tool asks for the model **`imr`**, and the proxy picks a model for each prompt the same way it does for
Claude Code: your profile, tiers, types, rules and fallbacks, the same status line, log and report.

### 1. Check what each level means at your API

imr thinks in levels (haiku, sonnet, opus, fable, weakest to strongest). At OpenAI's own API each one
already has a model: `gpt-6-luna`, `gpt-6.1-terra`, `gpt-6.2-sol` and `gpt-6.3-astra`
([prices](CODEX-ANTIGRAVITY.md#which-model-each-level-means)). Change any of them, or, at
[another API](#another-api-than-openais), name your own:

```sh
imr openai                               # the address, each level, its price, who answers the rest
imr openai models fable=gpt-6.2-sol      # change one; the others stay
imr openai models --effort opus=high     # also send this reasoning effort with opus's model
imr openai models --reset                # back to imr's own choice
```

- At another API imr knows no models, so `imr` is refused until you name at least one.
- A level with no id is never chosen; the nearest one that has an id answers, a stronger one first.
- `--effort NAME=none` removes the tool's own reasoning effort for that level; `NAME=keep` (the
  default) sends what the tool sent. A new id for a level keeps its effort setting.
- `imr openai models opus=` removes opus's id.
- A running proxy uses the new ids from the next request; no restart.

These are your own settings (`proxy.openai.models` in the file `imr config path` shows). A project's
settings file may not set them: a cloned repository cannot choose where your requests go.

### 2. Point the tool at the proxy

```sh
imr openai run aider --model openai/imr     # starts the proxy, runs the tool with the address set
eval "$(imr openai env)"                    # or set it in this shell, for any tool you start from it
```

Both start the proxy if it is not running and set `OPENAI_BASE_URL` (read by the OpenAI SDKs) and
`OPENAI_API_BASE` (read by older tools such as aider and LangChain). In fish: `imr openai env | source`;
in PowerShell: `imr openai env | Invoke-Expression`. A tool with its own setting for the address takes
the one `imr openai` shows.

Then tell the tool to use the model `imr`. For your own code:

```python
from openai import OpenAI

client = OpenAI()  # reads OPENAI_BASE_URL and OPENAI_API_KEY
reply = client.chat.completions.create(model="imr", messages=[{"role": "user", "content": "…"}])
print(reply.model)  # the model that answered
```

When imr chose the model, the reply's `x-imr-model` header names the level that answered.

### Your key

The tool's own key goes through to the API on each request. imr never stores it, never writes it to a
log, and never sends it anywhere else. If `OPENAI_API_KEY` is not set when you run `imr openai run` or
`imr openai env` with the default address, imr says so, since the tool will need it.

### Another API than OpenAI's

Any API that speaks OpenAI's Chat Completions or Responses works: a gateway, Azure OpenAI's v1
endpoint, a local server.

```sh
imr openai upstream http://localhost:11434/v1   # with the version path
imr openai models haiku=small-model opus=big-model   # the ids that API uses
imr proxy restart                               # the address is read when the proxy starts
imr openai upstream --reset                     # back to https://api.openai.com/v1
```

If a tool already has `OPENAI_BASE_URL` pointing somewhere else, `imr openai run` stops and tells you
to make that the upstream, rather than quietly sending your requests to OpenAI instead.

### What is routed and what is not

- **Only the model `imr` is routed.** A request for a real model id goes on exactly as it came, so the
  cheap calls a tool makes by itself (titles, commit messages, a "weak model") stay where the tool
  sends them. The level names (`haiku`, `sonnet`, …) also work as plain names for their ids.
- **Chat Completions and Responses** (`POST /chat/completions`, `POST /responses`) are routed. Every
  other path (embeddings, files, audio, …) passes on unchanged.
- **A typed prompt is routed; the rest of its task keeps the model.** A request whose last message is
  a tool result is the same task going on, so it stays on the model its prompt was given. A Responses
  request that continues an earlier reply (`previous_response_id`) stays in that conversation.
- **Only the model changes**, and the reasoning effort when you set one. Messages, tools and every
  other field go as the tool sent them.
- `GET /models` lists the API's models plus `imr` and each level name, so a tool that checks the
  model exists accepts `imr`.

### When a model fails

- **Your key may not use a model** (not found, no access): the request is sent again, before anything
  reaches the tool, to the level's fallback (`imr fallback set`), or else to the nearest level that has
  an id. That model is skipped for a while (`proxy.remember_minutes`), and `imr openai` says so.
- **Busy or rate-limited** (429, 503, overloaded): only a fallback you set is tried. Otherwise the
  error goes back to the tool, which usually waits and tries again.
- **Out of credit** (`insufficient_quota`): passed back as it is. Another model would fail the same way.
- **Routing itself fails** (the model file is missing, say): the request goes to your default model,
  so the tool keeps working.

### Pausing, pinning, shadow mode

`imr off`, `imr on`, `imr pin opus` and `imr unpin` apply to these tools as they do to Claude Code. With
routing off, `imr` means your default model. In shadow mode (`imr config set mode shadow`) every request
goes to the default model and the log records what routing would have done.

### What the report can and cannot say

`imr status`, `imr why` and the log show these prompts like Claude Code's. `imr report` counts them but
leaves them out of the saving estimate, which is for Claude. Token counts for a streamed
reply are logged only when the tool asked for them (`stream_options.include_usage`); the proxy does not
add that to the request.

## Tools that take a model on the command line

```sh
imr config set command 'aider --model {model} --message {prompt}'
imr config set target command
imr run "add a test for the parser"      # routes the prompt, then runs the command with that model
imr run --dry-run "…"                    # print the command instead
```

The prompt is always one argument, never read by a shell. Without `{prompt}` it goes to the tool's
standard input. `{model}` gets the model id from the model list (`imr models`); this sends one prompt
per run and does not follow a conversation.

## Any language: `imr serve`

```sh
imr serve        # http://127.0.0.1:4748
curl -s http://127.0.0.1:4748/route -d '{"prompt": "rename this variable"}'
```

It answers with the model, the level, the type and the reason, and sends nothing anywhere. It listens on
127.0.0.1 only.

## Python

```python
from intelligent_model_router import Router

router = Router()
route = router.route("rename this variable")
print(route.model, route.reason)
```

`router.session()` keeps a conversation's level across follow-ups, as the proxy does.
