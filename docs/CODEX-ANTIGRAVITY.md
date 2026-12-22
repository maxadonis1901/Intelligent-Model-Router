# Codex and Antigravity

imr routes OpenAI Codex across the GPT models and Google Antigravity across the Gemini models, the way
it routes Claude Code across the Claude models. Each prompt is scored on your machine, and the request
goes to the cheapest model that will do it well.

```sh
imr codex            # Codex, routed. Takes every option codex does
imr antigravity      # Antigravity's command line (agy), routed. Also: imr agy
```

**These commands are newer than version 1.0.0,** the one `pip` installs today. Until the next release, install
from GitHub:

```sh
pip install "intelligent-model-router @ git+https://github.com/sherwinvishesh/Intelligent-Model-Router#subdirectory=python"
```

If you already have 1.0.0, use this instead. The code on GitHub still carries that number, so without
`--force-reinstall` pip changes nothing:

```sh
pip install --force-reinstall --no-deps "intelligent-model-router @ git+https://github.com/sherwinvishesh/Intelligent-Model-Router#subdirectory=python"
imr proxy restart
```

**What has been tested.** Both sides of the proxy, and both commands, are covered by imr's own tests
against stand-ins for the tools and the APIs. **Neither has been run with the real Codex or the real
Antigravity yet.** The setups follow those tools' own docs and Codex's source, read on 2026-12-22.
[What is not proven yet](#what-is-not-proven-yet) lists what to watch for. If something does not work,
please open an issue.

## Which model each level means

imr thinks in four levels. These are the models it ships for each one, with the API price per million
tokens (input / cached input / output):

| Level | Codex (OpenAI) | Price | Antigravity (Gemini) | Price |
|---|---|---|---|---|
| haiku | `gpt-6-luna` | $0.10 / $0.01 / $0.50 | `gemini-3.5-flash-lite` | $0.30 / $0.03 / $2.50 |
| sonnet | `gpt-6.1-terra` | $1 / $0.05 / $5 | `gemini-helium` | $1.50 / $0.075 / $7.50 |
| opus | `gpt-6.2-sol` | $2 / $0.10 / $10 | `gemini-4-neon` | $3 / $0.15 / $15 |
| fable | `gpt-6.3-astra` | $8 / $0.40 / $40 | `gemini-4-carbon` | $4 / $0.20 / $20 |

The GPT models cost more for a whole request above 272,000 input tokens: twice the input price and one
and a half times the output price. imr counts that when it works out whether moving to a cheaper model
pays.

The pairing is imr's choice, by price and by what each company says its model is for. Nothing has
measured yet how well these models do on the prompts each level gets. Change any of them:

```sh
imr openai                                  # each level, its model and price, and where requests go
imr openai models fable=gpt-6.2-sol         # no Astra on your plan? let Sol take the hardest prompts
imr openai models --effort opus=high        # also set the reasoning effort for a level
imr openai models --reset                   # back to the models above
imr gemini models sonnet=gemini-3.8-flash   # the same for Gemini
```

Your profile, tiers, types, rules, `imr pin`, `imr off` and shadow mode apply to these tools as they do to
Claude Code. With routing off, or when imr cannot decide, the model is the one for your default level
(sonnet, unless you changed it).

## Codex

You need Codex installed and signed in (`codex login`), with ChatGPT or with an API key.

```sh
imr codex                       # the terminal app
imr codex "fix the login bug"   # with a first prompt
imr codex exec "add tests"      # one run, no screen
```

`imr codex` checks how you are signed in, starts the proxy if it is not running, and starts Codex with
the model `imr`. It passes its settings on the command line, so **your `config.toml` is not changed** and
a plain `codex` works as before.

| Your sign-in | Where requests go | What pays |
|---|---|---|
| ChatGPT | `https://chatgpt.com/backend-api/codex`, as Codex does itself | your ChatGPT plan's Codex limits |
| API key (`codex login --with-api-key`, `OPENAI_API_KEY`, or `CODEX_API_KEY` for `exec`) | `https://api.openai.com/v1` | your API account, per token |

- `imr codex -m gpt-6.2-sol` uses that model as it is. Only the model `imr` is routed.
- `login`, `mcp`, `--version` and the like go straight to Codex.
- Sign-ins such as Amazon Bedrock's are not supported, and imr says so instead of guessing.

### The Codex app, the IDE extension and plain `codex`

```sh
imr connect codex               # shows the change to ~/.codex/config.toml, then asks
imr proxy start                 # the proxy must be running for a connected tool
imr connect codex --remove      # puts your own model and provider back
```

This writes the model `imr` and a provider named `imr` to Codex's own settings, which its app and
extension read too. Every other setting stays, and a copy of the file as it was is kept next to it
(`config.toml.before-imr`). `--print` shows the change and writes nothing.

While Codex is connected and the proxy is not running, Codex cannot reach a model: start the proxy, or
remove the connection. `imr doctor` says when that is the case.

## Antigravity

Antigravity has no setting for another address while you are signed in with a Google account. What it
does have is a **gateway** setting, and imr uses it. Two things follow:

- **You need a Gemini API key** ([Google AI Studio](https://aistudio.google.com/apikey)) in
  `GEMINI_API_KEY`. Google's docs say a gateway and a Google sign-in cannot be used at the same time.
- **It is billed per token to that key.** The quota that comes with a Google AI plan is not used. If
  your plan covers all you do, routing will not save you money here.

```sh
export GEMINI_API_KEY=...       # your key; imr never stores or logs it here
imr antigravity                 # or: imr agy -p "explain this repo"
```

This sets the gateway for that one run, with the model `imr`. Your Antigravity settings are not changed.
It needs `agy` 1.2.15 or newer, on macOS or Linux.

### The Antigravity app

The desktop app (2.15.0 or newer) does not read your shell's settings, so it needs its settings file:

```sh
imr connect antigravity         # shows the change to ~/.antigravity/settings.json, then asks
imr proxy start
imr connect antigravity --remove
```

**This writes your Gemini API key into that file,** since that is the only place the app reads it from. The
file is made readable by you alone, and the key is masked on screen. Restart the app afterwards. Its
status bar should show "Connected: Enterprise Gateway". `--remove` takes the key out again.

The web version of Antigravity cannot be routed: it does not run on your machine.

## How it works

One proxy on 127.0.0.1:4747 serves every tool, each on its own path:

| Path | For | Sends to |
|---|---|---|
| `/v1/messages` | Claude Code | `proxy.upstream` |
| `/openai/v1` | Codex with an API key, and other OpenAI-style tools | `proxy.openai.upstream` |
| `/chatgpt/v1` | Codex signed in with ChatGPT | ChatGPT's Codex address |
| `/v1beta`, `/v1beta1`, `/v1alpha` | Antigravity, and other Gemini-style tools | `proxy.gemini.upstream` |

- **A prompt you type is routed; the rest of its task keeps the model.** Tool results, retries and
  Codex's summary of a long conversation stay where the prompt went.
- **The cache decides when to step down,** with these models' own prices.
- **Only the model changes,** and the effort if you set one. Messages, tools and instructions go as the
  tool sent them.
- **If your account cannot use a model,** the request goes to the nearest level that works, before
  anything reaches the tool, and imr skips that model for a while.
- **Your sign-in passes through.** imr never writes a token or key to a log.
- `imr status`, `imr why` and the log cover these prompts too. `imr report` counts them but leaves them
  out of its saving estimate, which is for Claude.

Any other Gemini-style tool can use the same side: set its base address to `http://127.0.0.1:4747` and
its model to `imr`. `imr gemini` shows both.

## What is not proven yet

**Codex**

- **The model `imr` in the real Codex.** Codex may say "Unknown model imr is used. This will use fallback
  model metadata", most likely with an API key. It then assumes a 272,000-token window, so it may
  summarise long conversations earlier than it needs to.
- **The name of the model that answered.** Codex compares it with the model it asked for. imr corrects
  the reply's header but not the events inside the stream, so a notice about a different model is
  possible.
- **Going back to old conversations.** Codex may list only the ones started with the same provider when
  you resume.
- **Models your plan lacks.** imr treats ChatGPT's "model is not supported" answer as "not available" and
  moves on. The exact wording of that answer was not confirmed.

**Antigravity**

- **A local address.** Google's docs show only https gateways. Nothing says that `http://127.0.0.1` is
  refused, and nothing says that it is allowed.
- **Personal use.** The setting is documented for companies. No page says that a personal user may not
  use it.
- **The model name `imr`.** Other gateways use names of their own, so it should be accepted.

## Sources

Read on 2026-12-22.

- Codex: [models](https://developers.openai.com/codex/models),
  [settings](https://developers.openai.com/codex/config-reference),
  [prices](https://developers.openai.com/api/docs/pricing) and
  [its source](https://github.com/openai/codex).
- Antigravity:
  [connecting to a gateway](https://docs.cloud.google.com/gemini/enterprise/docs/ai-developer-tools/connect-enterprise-gateway)
  and [installing `agy`](https://antigravity.google/docs/install).
- Gemini: [models](https://ai.google.dev/gemini-api/docs/models) and
  [prices](https://ai.google.dev/gemini-api/docs/pricing).
