# Settings

Most people pick a profile in `imr setup` and never open a settings file. This page is for when you
want more: your own lines between models, a type of prompt that always goes to one model, a word that
forces a choice, or a fallback.

There are three ways to change anything here, and they write the same files:

- **`imr settings`** opens a page in your browser. Drag the lines between models and watch which sample
  prompts move and what a mix of prompts costs. Nothing is saved until you press Review and save.
- **One-line commands**: `imr profile`, `imr tiers`, `imr types`, `imr rules`, `imr fallback` and
  `imr config set`. See [the command reference](CLI.md).
- **The file itself**, in any editor. Every file imr writes starts with a `$schema` line, so editors
  that read JSON Schema check it as you type.

`imr config show` prints the settings in use; `imr config show --origin` adds which layer each one
came from. When settings have a problem, every command says which and where, and `imr doctor` checks
them with everything else.

## Where settings come from

Each layer changes only what it names; everything else comes from the layer below.

| Layer, lowest first | Where |
|---|---|
| Defaults | shipped with imr (the table below) |
| Profile | the one `profile` names, `balanced` unless you choose another |
| Your settings | `~/.config/intelligent-model-router/config.json` (`$XDG_CONFIG_HOME` if set); on Windows `%APPDATA%\intelligent-model-router\config.json` |
| This project's settings | `.intelligent-model-router.json` in the folder you work in or the nearest one above it |
| Environment | the `IMR_*` variables, [listed below](#environment) |
| Flags | options given to one command, for that command only |

`imr config path` prints where each file is on your machine. `IMR_CONFIG_HOME` moves your settings
folder.

A project's settings apply to everyone who works in that repository once the file is committed, so a
team can agree that security prompts in this codebase always go to Opus. Commands that take
`--project` write there; a new file goes at the top of the git repository.

One proxy serves every Claude Code session on your computer, and it reads the project settings of the
folder it was started in. When you run `imr claude` in a folder whose project settings differ, imr says
so; `imr proxy restart` run in that folder makes the proxy use them.

**A project's file may change routing only.** It arrives with any repository you clone, so it may not
set `command`, `target`, `model_source`, `proxy` or `log`: otherwise a repository could choose what
`imr run` starts, which model files load, where your requests and sign-in go, or where your prompts
are written. Those are marked *yours only* below; a project file that sets one is refused with a
message that says which.

Setting a value to `null` in a higher layer removes what a lower one set. For example, a project that
sets `"types": {"security": null}` takes away the profile's floor for security prompts.

## How a prompt is routed

The model reads the prompt and gives two things: a **type** (one of [24](TYPES.md)) with how sure it
is, and a **complexity** from 0 to 1 with how sure it is. A score of 0.8 means "harder than 80% of a
balanced mix of prompts". Then, in this order:

1. **A rule that says always.** The first rule whose pattern is in the prompt and names a `model`.
2. **No score** (the model could not run, and routing was told to carry on): the `default_model`.
3. **The type's own setting**, if the type is at least `type_min_confidence` sure: always a model, or
   the type's own tiers.
4. **The tiers.** The complexity falls between two lines; that tier's model answers.
5. **Unsure.** If the complexity is less than `unsure.below_confidence` sure, the prompt moves one
   tier up (`escalate`, the default), goes to the `default_model` (`default`), or stays where it is
   (`none`).
6. **The type's floor and ceiling** (`min_model`, `max_model`), then **the rule's**. A rule is your
   explicit word, so it has the last say.
7. **Context fit.** A conversation too long for the chosen model moves to one that can hold it.
8. **Fallback**, when the chosen model is not available right now.

In a conversation two more things apply (`session`):

- **Follow-ups keep the task's level.** "continue", "now add tests" or "that didn't work" are short and
  would score as trivial; they keep the level of the prompt they follow.
- **Moving up is immediate; moving down waits until it pays.** The conversation is cached for the
  model it is on, and a weaker model has to read it all again at full price. A step down happens when
  it costs less than staying.

Every decision carries a one-line reason, such as `debugging, 0.71 hard: between your 0.60 and 0.90
lines, so opus`. `imr why` shows it for the last prompt; `imr route "…"` for any prompt.

## Tiers

Tiers are the models, easiest prompts first, each with its **share** of a balanced mix of prompts.
Shares add up to 100%. Because complexity is spread evenly over that mix, a share is also a line on
the scale: `haiku 20%, sonnet 40%, opus 30%, fable 10%` puts the lines at 0.2, 0.6 and 0.9.

```sh
imr tiers                                       # the tiers in use, with the lines
imr tiers set 'haiku 30%, sonnet 50%, opus 20%' # your own
imr tiers set --type debugging 'sonnet 50%, opus 50%'
imr config unset tiers                          # back to the profile's
```

Real coding work is easier than the balanced mix (more "rename this", fewer design problems), so the
cheaper tiers get somewhat more than their share in practice. `imr report` shows your own split.

In a file:

```json
{
  "tiers": [
    {"model": "haiku", "share": 0.3},
    {"model": "sonnet", "share": 0.5},
    {"model": "opus", "share": 0.2}
  ]
}
```

## Types

A type follows the tiers unless you set something for it: always one model, at least or at most a
model, or its own tiers.

```sh
imr types                                     # each type and what is set for it
imr types set security --min opus             # never below Opus
imr types set conversation haiku              # always Haiku
imr types set writing_editing --max sonnet    # never above Sonnet
imr types reset security                      # the profile's setting applies again
imr types off security                        # no setting at all, not even the profile's
```

```json
{
  "types": {
    "security": {"min_model": "opus"},
    "conversation": {"model": "haiku"},
    "debugging": {"tiers": [{"model": "sonnet", "share": 0.5}, {"model": "opus", "share": 0.5}]}
  }
}
```

A type's setting is used only when the model is at least `type_min_confidence` (0.6) sure of the type;
types are right about 91% of the time overall and 93% at that level.

## Rules

A rule is a regular expression, searched anywhere in the prompt without regard to case. Rules are
checked in order and the first that matches applies.

```sh
imr rules add 'migration|schema change' --min opus
imr rules add '^/quick\b' --model haiku
imr rules                       # numbered, in the order they are checked
imr rules remove 2
```

```json
{
  "rules": [
    {"match": "migration|schema change", "min_model": "opus"},
    {"match": "^/quick\\b", "model": "haiku"}
  ]
}
```

## Fallbacks

What to try, in order, when a model is not available: not on your plan, overloaded or rate limited.
The default sends Fable's prompts to Opus. A spend cap or running out of credit is never retried on
another model, since that would fail the same way.

```sh
imr fallback                         # the chains in use
imr fallback set opus sonnet         # if Opus is busy, Sonnet
imr fallback off fable               # pass Fable's errors on instead
imr fallback reset opus
```

A model the account cannot use is skipped for `proxy.remember_minutes` (60) after its first refusal,
so later prompts go straight to the fallback. The status line says so: `opus (fable unavailable)`.

## Other models

`models` changes a shipped model or adds your own. A model with no `rank` can still be a tier or a
fallback; it is placed below the first ranked model after it in the tiers.

```json
{
  "models": {
    "opus": {"id": "claude-opus-5-5", "price": {"input": 4, "output": 20}},
    "local": {"id": "qwen3-coder", "label": "Local Qwen", "context": 131072}
  }
}
```

## The decision log

Off by default. When on, each decision is one JSON line with its time, model, reason and scores, and
the prompt's length. The prompt itself is written only with `log.prompts`. The file is readable by you
only and moved aside at 20 MB.

```sh
imr config set log.enabled true
imr report                  # where your prompts went, and what that saved
```

## Profiles

<!-- generated: profiles -->

| Profile | Tiers, easiest prompts first | What it means |
|---|---|---|
| `best-quality` | sonnet 20%, opus 40%, fable 40% | No Haiku. The hardest 40% go to Fable. Security and architecture never below Opus. |
| `balanced` (default) | haiku 20%, sonnet 40%, opus 30%, fable 10% | Easy prompts to Haiku, most to Sonnet and Opus, the hardest 10% to Fable. Security never below Sonnet. |
| `save-money` | haiku 40%, sonnet 45%, opus 15% | The easiest 40% to Haiku, the hardest 15% to Opus, no Fable. |
| `max-savings` | haiku 60%, sonnet 35%, opus 5% | The easiest 60% to Haiku, only the hardest 5% to Opus, no Fable. |

<!-- end generated: profiles -->

`imr profile use save-money` switches. It clears the tiers, type settings, default model and `unsure`
settings you set yourself in that file, so the profile's apply, and says which it cleared; the rest of your settings stay.

### Your own profiles

Choose **Custom…** in `imr setup`, or run `imr profile new`. A full-screen editor opens with the
tiers as one bar. As you change it, it shows what the mix costs next to sending everything to Opus,
and where five sample prompts would go.

| Key | What it does |
|---|---|
| `←` `→` (`[` `]` for 5%) | move the edge on the right of the chosen tier |
| `↑` `↓`, `tab`, `1`-`9` | choose a tier |
| `m` (`M` back) | change the chosen tier's model |
| `+` / `-` | split the chosen tier in two / remove it |
| `s`, `u`, `d` | the lowest model for security prompts, what to do when unsure, the model when imr cannot run |
| `p` | start again from another profile |
| `r` | undo everything |
| `enter` / `esc` | name it and save / leave without saving |

When input or output is piped, the same choices are asked one line at a time.

The profile is saved as a short text file in the `profiles` folder of your settings folder
(`imr profile list` prints where). Its name is the file's name:

```text
name: night-owl
label: Night owl
about: haiku 50% · sonnet 45% · opus 5%. Security at least opus.
tiers: haiku 50%, sonnet 45%, opus 5%
default: haiku
unsure: escalate
type security: at least opus
```

You can edit it by hand: `type NAME:` takes `always X`, `at least X`, `at most X` or its own tiers.
A running proxy uses the change from the next prompt. A file that does not read back is listed by
`imr profile list` with the reason, and is not used.

To use a profile on another computer, send the file, or the share code `imr profile share` prints (it
starts with `imr1.` and holds the same text, compressed):

```sh
imr profile share night-owl --copy       # print the code and copy it
imr profile import imr1.eNpV... --use    # on the other computer; also takes a file, or - for stdin
imr profile import night-owl.txt --name owl2   # keep both when the name is taken
```

A profile is checked against the models on the computer that imports it: one that names a model that
computer does not have is refused, with the model to add first. Imports never replace a profile of the
same name unless you say `--force`; one that is the same is left as it is.

```sh
imr profile list                  # built-in and yours
imr profile use night-owl         # --project for this project only
imr profile new --from save-money # start from another profile
imr profile edit night-owl        # a built-in one is copied first
imr profile remove night-owl
```

## Every setting

<!-- generated: settings -->

Every setting, as `imr config set` and the settings files name it. *Yours only* marks the ones a
project's file may not set. Defaults marked *from the profile* depend on the profile in use
(see [Profiles](#profiles)).

| Setting | Values | Default | Environment | What it does |
|---|---|---|---|---|
| `version` | `1` | `1` |  | Config format version. |
| `profile` | string | `"balanced"` | `IMR_PROFILE` | The starting point, applied just above the built-in defaults: best-quality, balanced, save-money, max-savings, or one of your own (`imr profile list`). Anything set in this file or a higher layer wins over it. |
| `target` *yours only* | `claude-code`, `command` | `"claude-code"` | `IMR_TARGET` | What `imr run` launches: Claude Code, or the `command` template. |
| `mode` | `proxy`, `launcher`, `shadow` | `"proxy"` | `IMR_MODE` | How `imr claude` routes Claude Code. proxy (default): every prompt you type, through a local proxy. launcher: the first prompt picks the model for the whole session. shadow: the proxy changes nothing and logs what it would have done, for `imr report`. |
| `tiers` | list | from the profile | `IMR_TIERS` | Which model answers which part of the complexity scale. Set by the profile; `imr tiers set` changes it. |
| `types` | object | none |  | Per-type settings. A type follows the tiers unless set here: always one model, at least and/or at most a model, or its own tiers. null removes a setting made by a lower layer. |
| `type_min_confidence` | number, 0 to 1 | `0.6` | `IMR_TYPE_MIN_CONFIDENCE` | A type setting is used only when the model is at least this sure of the type. |
| `default_model` | string | from the profile | `IMR_DEFAULT_MODEL` | Used when the model is unsure of the level and `unsure.action` is "default". |
| `unsure` | object |  |  | What happens when the model is not sure how hard a prompt is. |
| `unsure.below_confidence` | number, 0 to 1 | `0.2` | `IMR_UNSURE_BELOW` | The level counts as unsure when the model's complexity confidence is below this. At 0.2, about 1 prompt in 20. |
| `unsure.action` | `escalate`, `default`, `none` | `"escalate"` | `IMR_UNSURE_ACTION` | escalate: one tier up; default: use default_model; none: keep the tier's model. |
| `unsure.cut` | boolean | `false` | `IMR_UNSURE_CUT` | Also treat a prompt that was too long to read in full as unsure. |
| `rules` | list | none |  | Checked first, in order; the first rule whose `match` is found in the prompt applies. `match` is a regular expression, searched case-insensitively. |
| `fallbacks` | object | `{"fable": ["opus"]}` |  | What to use, in order, when a model is not available (not on your plan, overloaded or rate limited). An empty list or null means no fallback: the error is passed on. |
| `models` | object | none |  | Adds to or changes the shipped model list, by short name. null removes an entry made by a lower layer. |
| `session` | object |  |  | How a conversation keeps its model from one prompt to the next. |
| `session.step_down` | `when_cheaper`, `never`, `always` | `"when_cheaper"` | `IMR_STEP_DOWN` | Moving to a weaker model during a conversation. when_cheaper (default): only when it saves money even after the prompt cache is paid for again; never: keep the stronger model until the conversation ends or is cleared; always: route every prompt on its own. Moving up is always allowed. |
| `session.followups` | boolean | `true` | `IMR_FOLLOWUPS` | Short follow-ups such as "continue" or "now add tests" keep the level of the task they follow, instead of being scored as trivial on their own. |
| `log` *yours only* | object |  |  | The decision log, for `imr why` and `imr report`. Off by default. It keeps the scores, the model and the reason; the prompt text only if `prompts` is true. |
| `log.enabled` *yours only* | boolean | `false` | `IMR_LOG` | Keep the decision log. `imr config set log.enabled true` turns it on. |
| `log.prompts` *yours only* | boolean | `false` | `IMR_LOG_PROMPTS` | Also keep each prompt's text. Off by default. |
| `log.path` *yours only* | string or null | `null` | `IMR_LOG_PATH` | The log file. Default: decisions.jsonl in the state folder (see `imr config path`). |
| `proxy` *yours only* | object |  |  | The local proxy Claude Code talks to. Read from your own settings and the environment; a project file cannot change it. |
| `proxy.port` *yours only* | integer | `4747` | `IMR_PORT` | The port on 127.0.0.1. Default 4747. |
| `proxy.upstream` *yours only* | string | `"https://api.anthropic.com"` | `IMR_UPSTREAM` | Where requests go on to. Default https://api.anthropic.com. |
| `proxy.idle_minutes` *yours only* | number | `15` | `IMR_PROXY_IDLE` | Free the model's memory after this many minutes without a prompt; it loads again on the next one. 0 keeps it loaded. Default 15. |
| `proxy.remember_minutes` *yours only* | number | `60` |  | How long a model the account cannot use (say, Fable not on the plan) is skipped before it is tried again. Default 60. |
| `proxy.openai` *yours only* | object |  |  | Routing for Codex (imr codex) and other tools that speak the OpenAI API: point them at http://127.0.0.1:4747/openai/v1 and ask for the model imr. |
| `proxy.openai.upstream` *yours only* | string | `"https://api.openai.com/v1"` | `IMR_OPENAI_UPSTREAM` | The OpenAI-style API requests go on to, with its version path. Default https://api.openai.com/v1. Changing it needs a proxy restart. |
| `proxy.openai.models` *yours only* | object | none |  | The model id each of your short names means at that API, e.g. {"haiku": "gpt-6-luna", "sonnet": "gpt-6.1-terra", "opus": "gpt-6.2-sol", "fable": "gpt-6.3-astra"}, which is what OpenAI's own API gets when you set none. Once you name one, only yours are used: a short name with no id is never chosen, and the nearest one that has an id answers. null removes a lower layer's setting. |
| `proxy.gemini` *yours only* | object |  |  | Routing for Antigravity (imr antigravity) and other tools that speak the Gemini API: point them at http://127.0.0.1:4747 and ask for the model imr. |
| `proxy.gemini.upstream` *yours only* | string | `"https://generativelanguage.googleapis.com"` | `IMR_GEMINI_UPSTREAM` | The Gemini API requests go on to, without a version path. Default https://generativelanguage.googleapis.com. Changing it needs a proxy restart. |
| `proxy.gemini.models` *yours only* | object | none |  | The model id each of your short names means at that API, e.g. {"haiku": "gemini-3.5-flash-lite", "sonnet": "gemini-helium", "opus": "gemini-4-neon", "fable": "gemini-4-carbon"}, which is what Google's own API gets when you set none. Once you name one, only yours are used: a short name with no id is never chosen, and the nearest one that has an id answers. null removes a lower layer's setting. |
| `command` *yours only* | string or null | `null` | `IMR_COMMAND` | Generic adapter, e.g. "my-tool --model {model} {prompt}". Must contain {model}. |
| `scorer` *yours only* | `local`, `jev`, `decisions` | `"local"` | `IMR_SCORER` | What scores each prompt. local (default): IMR-MODEL on this machine; nothing is sent anywhere. jev: TypeSafe's jev API, key in TYPESAFE_API_KEY. decisions: OpenAI's Decisions API (gpt-6-luna), key in OPENAI_API_KEY. The two APIs receive every prompt scored and bill per token; if one fails, the prompt goes to default_model. Your own settings only: a project file may not set it. |
| `model_source` *yours only* | object |  |  | Where the scoring model comes from. Your own settings only: a project file may not set it. |
| `model_source.repo` *yours only* | string | `"sherwinvishesh/intelligent-model-router-engine"` | `IMR_MODEL_REPO` | The Hugging Face repository the model is downloaded from, as owner/name. |
| `model_source.revision` *yours only* | string | `"pinned"` | `IMR_MODEL_REVISION` | "pinned" (default): the model this library version was tested with. Or a branch, tag or commit. |
| `model_source.device` *yours only* | string | `"auto"` | `IMR_DEVICE` | Where the model runs: auto (default: an NVIDIA GPU, then the Mac GPU, then the CPU), cpu, mps (Mac GPU), cuda or cuda:N. |
| `model_source.path` *yours only* | string or null | `null` | `IMR_MODEL_PATH` | A local model directory; skips the download. |
| `model_source.offline` *yours only* | boolean | `false` | `IMR_OFFLINE` | Never contact the network; use the cache or path only. |

<!-- end generated: settings -->

## Environment

Each variable sets one setting for as long as it is in the environment, above every file. A value
that cannot be read stops imr with a message naming it, such as `environment IMR_PORT: 'abc' is not a
whole number`.

<!-- generated: environment -->

| Variable | Sets | Read as |
|---|---|---|
| `IMR_PROFILE` | `profile` | as given |
| `IMR_TARGET` | `target` | as given |
| `IMR_MODE` | `mode` | as given |
| `IMR_DEFAULT_MODEL` | `default_model` | as given |
| `IMR_TYPE_MIN_CONFIDENCE` | `type_min_confidence` | a number |
| `IMR_UNSURE_BELOW` | `unsure.below_confidence` | a number |
| `IMR_UNSURE_ACTION` | `unsure.action` | as given |
| `IMR_UNSURE_CUT` | `unsure.cut` | 1/0, true/false, yes/no, on/off |
| `IMR_STEP_DOWN` | `session.step_down` | as given |
| `IMR_FOLLOWUPS` | `session.followups` | 1/0, true/false, yes/no, on/off |
| `IMR_LOG` | `log.enabled` | 1/0, true/false, yes/no, on/off |
| `IMR_LOG_PROMPTS` | `log.prompts` | 1/0, true/false, yes/no, on/off |
| `IMR_LOG_PATH` | `log.path` | as given |
| `IMR_PORT` | `proxy.port` | a whole number |
| `IMR_UPSTREAM` | `proxy.upstream` | as given |
| `IMR_PROXY_IDLE` | `proxy.idle_minutes` | a number |
| `IMR_OPENAI_UPSTREAM` | `proxy.openai.upstream` | as given |
| `IMR_GEMINI_UPSTREAM` | `proxy.gemini.upstream` | as given |
| `IMR_COMMAND` | `command` | as given |
| `IMR_SCORER` | `scorer` | as given |
| `IMR_MODEL_REPO` | `model_source.repo` | as given |
| `IMR_MODEL_REVISION` | `model_source.revision` | as given |
| `IMR_MODEL_PATH` | `model_source.path` | as given |
| `IMR_DEVICE` | `model_source.device` | as given |
| `IMR_OFFLINE` | `model_source.offline` | 1/0, true/false, yes/no, on/off |
| `IMR_TIERS` | `tiers` | as `imr tiers set` takes it, e.g. `haiku 30%, sonnet 50%, opus 20%` |

<!-- end generated: environment -->

Two more are read by imr itself, not as settings: `IMR_CONFIG_HOME` (your settings folder) and
`IMR_STATE_HOME` (the log and the proxy's files). The model is kept in the Hugging Face cache
(`~/.cache/huggingface`, or `HF_HOME`).

## Newer versions of a model

Each name stands for a family, not one version: `opus` means the newest Opus. When Anthropic releases
a new version (say `claude-opus-5-6` after `claude-opus-5-5`), imr starts using it on its own:

- `imr models update` fetches the current model list with its ids and prices.
- The proxy also learns it from traffic. When Claude Code asks for a newer version of a family than the
  list has and Anthropic answers, imr remembers that version (in `models-seen.json` in its state
  folder) and routes that family's prompts to it from then on. Only an answered request counts, so a
  version your account cannot use is never learned.
- A version is only ever replaced by a later one of the same family. `imr models` marks a learned one
  `✓ newer`.

A new family (a new name, not a new version of Haiku, Sonnet, Opus or Fable) needs a new release of
imr, which places it on the ladder with the others. Until then you can add it yourself under
[`models`](#other-models) with a `rank`.

## Models and prices

<!-- generated: models -->

| Name | Model id | Input | Output | Context |
|---|---|---|---|---|
| `haiku` | `claude-haiku-5-5` | $0.1 | $0.5 | 1,000,000 |
| `sonnet` | `claude-sonnet-5-5` | $2 | $10 | 1,000,000 |
| `opus` | `claude-opus-5-5` | $4 | $20 | 1,000,000 |
| `fable` | `claude-fable-5-2` | $8 | $40 | 1,000,000 |

Prices are US dollars per million tokens, as shipped on 2026-12-07; `imr models update` fetches newer ones.

<!-- end generated: models -->

The prices are used for the cost figures in `imr settings`, `imr report` and the step-down decision;
they never change what Anthropic bills.
