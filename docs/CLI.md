# The `imr` command

Everything here is also in `imr --help` and `imr COMMAND --help`. Three commands cover most days:

```sh
imr setup       # once: a profile, the model download, the status line
imr claude      # Claude Code, routed
imr why         # where the last prompt went, and why
```

Every command that changes a setting writes your own settings file, unless it takes `--project` and
you give it: then it writes this repository's `.intelligent-model-router.json`, shared with everyone
who works in it. [Settings](CONFIG.md) explains the layers.

Errors are one line saying what went wrong and an arrow saying what to do next. Commands with
`--json` print a stable format for scripts; colour is left out when the output is not a terminal or
`NO_COLOR` is set.

<!-- generated: cli -->

| Group | Commands |
|---|---|
| Start | [`setup`](#imr-setup), [`claude`](#imr-claude), [`codex`](#imr-codex), [`antigravity`](#imr-antigravity), [`connect`](#imr-connect), [`doctor`](#imr-doctor) |
| While you work | [`status`](#imr-status), [`on`](#imr-on), [`off`](#imr-off), [`pin`](#imr-pin), [`unpin`](#imr-unpin), [`run`](#imr-run) |
| Prompts | [`route`](#imr-route), [`score`](#imr-score), [`test`](#imr-test), [`why`](#imr-why), [`report`](#imr-report) |
| Settings | [`settings`](#imr-settings), [`config`](#imr-config), [`profile`](#imr-profile), [`tiers`](#imr-tiers), [`types`](#imr-types), [`rules`](#imr-rules), [`fallback`](#imr-fallback), [`models`](#imr-models) |
| Running parts | [`proxy`](#imr-proxy), [`openai`](#imr-openai), [`gemini`](#imr-gemini), [`serve`](#imr-serve), [`mcp`](#imr-mcp), [`plugin`](#imr-plugin), [`download`](#imr-download), [`statusline`](#imr-statusline), [`uninstall-hooks`](#imr-uninstall-hooks) |

Exit codes:

| Code | Meaning |
|---|---|
| 0 | done |
| 1 | a check failed, or the command could not finish |
| 2 | the command line is wrong |
| 3 | your settings have a problem (each one is listed) |
| 4 | the model cannot be loaded or downloaded |
| 5 | the proxy is not running or cannot start |
| 130 | stopped with Ctrl+C |

## Start

### `imr setup`

Set up routing for Claude Code in a minute.

Also: `imr init`.

```
imr setup [--scorer {local,jev,decisions}] [--profile PROFILE] [--mode {proxy,shadow,launcher}] [--custom] [--statusline | --no-statusline] [--alias | --no-alias] [--no-download] [--project] [--yes]
```

| Argument | What it does |
|---|---|
| `--scorer {local,jev,decisions}` | local (default: IMR-MODEL on this machine), jev or decisions |
| `--profile PROFILE` | best-quality, balanced, save-money, max-savings, or one of yours |
| `--mode {proxy,shadow,launcher}` | proxy (default), shadow or launcher |
| `--custom` | also set your own tiers, limits and log |
| `--statusline, --no-statusline` | show the routed model in Claude Code's status bar (asked if not given) |
| `--alias, --no-alias` | route every Claude Code session in this terminal (`claude` runs `imr claude`); else asked |
| `--no-download` | do not download the model now (local scorer) |
| `--project` | save the profile and mode for this folder, not just for you |
| `-y, --yes` | do not ask; use the defaults and the flags |

### `imr claude`

Start Claude Code with routing (any Claude Code options can follow).

```
imr claude [claude_args ...]
```

| Argument | What it does |
|---|---|
| `claude_args` | passed to Claude Code as they are |

### `imr codex`

Start OpenAI's Codex with routing (any Codex options can follow).

```
imr codex [...]
```

| Argument | What it does |
|---|---|
| `...` | passed to Codex as they are |

### `imr antigravity`

Start Google's Antigravity CLI with routing (any of its options can follow).

Also: `imr agy`.

```
imr antigravity [...]
```

| Argument | What it does |
|---|---|
| `...` | passed to Antigravity as they are |

### `imr connect`

Route the Codex or Antigravity app too, by changing the tool's own settings.

```
imr connect [TOOL]
```

#### `imr connect codex`

The Codex app, its IDE extension and plain `codex`.

```
imr connect codex [--remove] [--print] [--yes] [--sign-in {chatgpt,api-key}]
```

| Argument | What it does |
|---|---|
| `--remove` | take imr out of the settings again |
| `--print` | show what to add, change nothing |
| `-y, --yes` | do not ask before changing the file |
| `--sign-in {chatgpt,api-key}` | how Codex is signed in (default: ask Codex; chatgpt if it is not on PATH) |

#### `imr connect antigravity`

The Antigravity app and plain `agy`.

```
imr connect antigravity [--remove] [--print] [--yes]
```

| Argument | What it does |
|---|---|
| `--remove` | take imr out of the settings again |
| `--print` | show what to add, change nothing |
| `-y, --yes` | do not ask before changing the file |

### `imr doctor`

Check the setup and say how to fix each problem.

```
imr doctor [--load] [--json]
```

| Argument | What it does |
|---|---|
| `--load` | also load the model and time one prompt |
| `--json` | the checks as JSON |

## While you work

### `imr status`

Is the proxy running, and where did the last prompts go.

```
imr status [--json]
```

| Argument | What it does |
|---|---|
| `--json` | as JSON, for scripts |

### `imr on`

Route prompts (the default).

```
imr on
```

### `imr off`

Pass every request on unchanged, as if the proxy were not there.

```
imr off
```

### `imr pin`

Send every prompt to one model until `imr unpin`.

```
imr pin model
```

| Argument | What it does |
|---|---|
| `model` | haiku, sonnet, opus, fable, or any model id |

### `imr unpin`

Route prompts again after `imr pin`.

```
imr unpin
```

### `imr run`

Route one prompt, then launch the tool with that model.

```
imr run [prompt ...] [--file FILE] [--dry-run]
```

| Argument | What it does |
|---|---|
| `prompt` | the prompt; or -f FILE, or pipe it in |
| `-f, --file FILE` | read the prompt from a file |
| `--dry-run` | print the command instead of running it |

## Prompts

### `imr route`

Where a prompt would go, and why.

```
imr route [prompt ...] [--file FILE] [--json] [--verbose] [--pin MODEL] [--context-tokens N] [--fail-open]
```

| Argument | What it does |
|---|---|
| `prompt` | the prompt (or give -f FILE, or pipe it in) |
| `-f, --file FILE` | read the prompt from a file |
| `--json` | print the decision as JSON (a stable format) |
| `-v, --verbose` | show every step of the decision |
| `--pin MODEL` | send it to this model whatever it scores |
| `--context-tokens N` | the conversation's size so far, in tokens |
| `--fail-open` | if the model cannot run, use your default model |

### `imr score`

The type and complexity of a prompt.

```
imr score [prompt ...] [--file FILE] [--json]
```

| Argument | What it does |
|---|---|
| `prompt` | the prompt (or give -f FILE, or pipe it in) |
| `-f, --file FILE` | read the prompt from a file |
| `--json` | print the score as JSON |

### `imr test`

Route every prompt in a file (one per line).

```
imr test file [--json]
```

| Argument | What it does |
|---|---|
| `file` | a text file with one prompt per line, or - for stdin |
| `--json` | one JSON decision per line |

### `imr why`

Explain a logged decision.

```
imr why [id] [--json]
```

| Argument | What it does |
|---|---|
| `id` | the decision's id, or its first characters (default: the last one) |
| `--json` | print the record as JSON |

### `imr report`

What routing did and saved.

```
imr report [--days DAYS] [--json]
```

| Argument | What it does |
|---|---|
| `--days DAYS` | how far back to look (default: 7) |
| `--json` | print the figures as JSON |

## Settings

### `imr settings`

Change your settings on a page in the browser, seeing what each change does.

```
imr settings [--project] [--port PORT] [--no-open]
```

| Argument | What it does |
|---|---|
| `--project` | start on this project's settings, not yours |
| `--port PORT` | the port on 127.0.0.1 (default: any free port) |
| `--no-open` | print the address; don't open a browser |

### `imr config`

Show or change any setting.

```
imr config [ACTION]
```

#### `imr config show`

The settings in effect here.

```
imr config show [--json] [--origin]
```

| Argument | What it does |
|---|---|
| `--json` | every setting, as JSON |
| `--origin` | which file or layer set each one |

#### `imr config set`

Set one setting.

```
imr config set key value [--project]
```

For example:

```sh
imr config set log.enabled true
```

| Argument | What it does |
|---|---|
| `key` | a setting, with dots for nested ones (proxy.port) |
| `value` | read as JSON when it is (true, 3, ["opus"]); otherwise as text |
| `--project` | change this folder's shared settings, not your own |

#### `imr config unset`

Remove a setting from a file, so the layer below decides it.

```
imr config unset key [--project]
```

| Argument | What it does |
|---|---|
| `key` | the setting, e.g. log.enabled or unsure.action |
| `--project` | change this folder's shared settings, not your own |

#### `imr config path`

Where the settings, the log and the proxy's files are.

```
imr config path
```

### `imr profile`

Pick a profile, make your own, share it.

```
imr profile [ACTION]
```

#### `imr profile list`

The profiles, yours too, and the one in use.

```
imr profile list
```

#### `imr profile use`

Switch profile (your own tiers and type settings are cleared).

```
imr profile use name [--project]
```

| Argument | What it does |
|---|---|
| `name` | best-quality, balanced, save-money, max-savings, or one of yours |
| `--project` | change this folder's shared settings, not your own |

#### `imr profile new`

Make your own profile in the editor.

```
imr profile new [--from NAME] [--use] [--project]
```

| Argument | What it does |
|---|---|
| `--from NAME` | start from this profile (default: the one in use) |
| `--use` | switch to it once it is saved |
| `--project` | change this folder's shared settings, not your own |

#### `imr profile edit`

Change one of your profiles (a built-in one is copied first).

```
imr profile edit name
```

| Argument | What it does |
|---|---|
| `name` |  |

#### `imr profile share`

A profile's file and share code, to use it on another computer.

```
imr profile share [name] [--code] [--copy]
```

| Argument | What it does |
|---|---|
| `name` | default: the one in use |
| `--code` | print only the share code |
| `--copy` | also put the share code on the clipboard |

#### `imr profile import`

Add a profile from a file or a share code.

```
imr profile import source [--name NAME] [--use] [--force] [--project]
```

| Argument | What it does |
|---|---|
| `source` | a profile file, a share code (imr1....), or - to read it from stdin |
| `--name NAME` | save it under this name instead |
| `--use` | switch to it too |
| `--force` | replace one of yours with the same name |
| `--project` | change this folder's shared settings, not your own |

#### `imr profile remove`

Delete one of your profiles.

```
imr profile remove name [--yes]
```

| Argument | What it does |
|---|---|
| `name` |  |
| `--yes` | do not ask first |

### `imr tiers`

The share of prompts each model gets.

```
imr tiers [ACTION]
```

#### `imr tiers show`

The tiers in use.

```
imr tiers show
```

#### `imr tiers set`

Set them.

```
imr tiers set tiers [tiers ...] [--type TYPE] [--project]
```

For example:

```sh
imr tiers set 'haiku 30%, sonnet 50%, opus 20%'
```

| Argument | What it does |
|---|---|
| `tiers` | models and shares, easiest first, adding up to 100% |
| `--type TYPE` | tiers for one type of prompt only |
| `--project` | change this folder's shared settings, not your own |

### `imr types`

Per-type settings: security never below opus.

```
imr types [ACTION]
```

#### `imr types list`

The 24 types and any setting for each.

```
imr types list
```

#### `imr types set`

```
imr types set type [model] [--min MODEL] [--max MODEL] [--project]
```

For example:

```sh
imr types set security --min opus
imr types set conversation haiku
```

| Argument | What it does |
|---|---|
| `type` | one of the 24 types (imr types list) |
| `model` | always this model |
| `--min MODEL` | never below this model |
| `--max MODEL` | never above this model |
| `--project` | change this folder's shared settings, not your own |

#### `imr types reset`

Remove your setting for a type; the profile's applies again.

Also: `imr types clear`.

```
imr types reset type [--project]
```

| Argument | What it does |
|---|---|
| `type` | one of the 24 types (imr types list) |
| `--project` | change this folder's shared settings, not your own |

#### `imr types off`

No setting for this type at all, not even the profile's.

```
imr types off type [--project]
```

| Argument | What it does |
|---|---|
| `type` | one of the 24 types (imr types list) |
| `--project` | change this folder's shared settings, not your own |

### `imr rules`

Send prompts that match a pattern to a model.

```
imr rules [ACTION]
```

#### `imr rules list`

The rules, checked in order.

```
imr rules list
```

#### `imr rules add`

```
imr rules add pattern [--model MODEL] [--min MODEL] [--max MODEL] [--project]
```

For example:

```sh
imr rules add 'terraform|kubernetes' --min opus
```

| Argument | What it does |
|---|---|
| `pattern` | a regular expression, matched anywhere in the prompt, any case |
| `--model MODEL` | always this model |
| `--min MODEL` | never below this model |
| `--max MODEL` | never above this model |
| `--project` | change this folder's shared settings, not your own |

#### `imr rules remove`

Remove a rule by its number in imr rules list.

```
imr rules remove number [--project]
```

| Argument | What it does |
|---|---|
| `number` | the rule's number in imr rules list |
| `--project` | change this folder's shared settings, not your own |

### `imr fallback`

Which model to use when one is busy or not on your plan.

```
imr fallback [ACTION]
```

#### `imr fallback list`

The fallbacks in use.

```
imr fallback list
```

#### `imr fallback set`

```
imr fallback set model chain [chain ...] [--project]
```

For example:

```sh
imr fallback set fable opus sonnet
```

| Argument | What it does |
|---|---|
| `model` | the model that may not be available |
| `chain` | the models to try instead, in order |
| `--project` | change this folder's shared settings, not your own |

#### `imr fallback off`

Never fall back from this model; pass its errors on.

```
imr fallback off model [--project]
```

| Argument | What it does |
|---|---|
| `model` | the model whose errors are passed on |
| `--project` | change this folder's shared settings, not your own |

#### `imr fallback reset`

Remove your fallback for this model; the default applies.

```
imr fallback reset model [--project]
```

| Argument | What it does |
|---|---|
| `model` | the model whose fallback is removed |
| `--project` | change this folder's shared settings, not your own |

### `imr models`

The models imr knows: ids, prices, context sizes.

```
imr models [ACTION]
```

#### `imr models list`

The model list in use.

```
imr models list [--json]
```

| Argument | What it does |
|---|---|
| `--json` | as JSON, for scripts |

#### `imr models update`

Fetch the newest model list (ids and prices).

```
imr models update
```

## Running parts

### `imr proxy`

Start, stop or run the local proxy your tools talk to.

```
imr proxy [ACTION]
```

#### `imr proxy start`

Start it in the background (does nothing if it is running).

```
imr proxy start [--port PORT] [--upstream UPSTREAM]
```

| Argument | What it does |
|---|---|
| `--port PORT` | the port on 127.0.0.1 (default: proxy.port, 4747) |
| `--upstream UPSTREAM` | where requests go on to (default: proxy.upstream) |

#### `imr proxy restart`

Stop it and start it again, say after changing proxy settings.

```
imr proxy restart [--port PORT] [--upstream UPSTREAM]
```

| Argument | What it does |
|---|---|
| `--port PORT` | the port on 127.0.0.1 (default: proxy.port, 4747) |
| `--upstream UPSTREAM` | where requests go on to (default: proxy.upstream) |

#### `imr proxy run`

Run it in this terminal until Ctrl+C, saying where each prompt goes.

```
imr proxy run [--port PORT] [--upstream UPSTREAM]
```

| Argument | What it does |
|---|---|
| `--port PORT` | the port on 127.0.0.1 (default: proxy.port, 4747) |
| `--upstream UPSTREAM` | where requests go on to (default: proxy.upstream) |

#### `imr proxy stop`

Stop it.

```
imr proxy stop
```

#### `imr proxy status`

The same as imr status.

```
imr proxy status [--json]
```

| Argument | What it does |
|---|---|
| `--json` | as JSON, for scripts |

### `imr openai`

Route tools that speak the OpenAI API (the model imr).

```
imr openai [ACTION]
```

#### `imr openai show`

The address, the model of each level, and whether the proxy runs.

```
imr openai show [--json]
```

| Argument | What it does |
|---|---|
| `--json` | as JSON, for scripts |

#### `imr openai models`

Which model each level means.

```
imr openai models [NAME=ID ...] [--effort NAME=LEVEL] [--reset]
```

For example:

```sh
imr openai models opus=ID
```

| Argument | What it does |
|---|---|
| `NAME=ID` | e.g. opus=gpt-6.2-sol |
| `--effort NAME=LEVEL` | the reasoning effort to send with that level, e.g. opus=high; 'none' sends none, 'keep' keeps the tool's own (the default) |
| `--reset` | forget your choices; use the models imr ships |

#### `imr openai upstream`

Where requests go on to (default https://api.openai.com/v1).

```
imr openai upstream [url] [--reset]
```

| Argument | What it does |
|---|---|
| `url` | e.g. https://api.openai.com/v1 |
| `--reset` | back to the default |

#### `imr openai run`

Run a tool with OPENAI_BASE_URL set to the proxy (it starts the proxy).

```
imr openai run [COMMAND ...]
```

| Argument | What it does |
|---|---|
| `COMMAND ...` | the tool and its own arguments |

#### `imr openai env`

Print the lines that point this shell's tools at the proxy (it starts the proxy).

```
imr openai env
```

### `imr gemini`

The Gemini model of each level, for Antigravity and other Gemini tools.

```
imr gemini [ACTION]
```

#### `imr gemini show`

The address, the model of each level, and whether the proxy runs.

```
imr gemini show [--json]
```

| Argument | What it does |
|---|---|
| `--json` | as JSON, for scripts |

#### `imr gemini models`

Which model each level means.

```
imr gemini models [NAME=ID ...] [--effort NAME=LEVEL] [--reset]
```

For example:

```sh
imr gemini models opus=ID
```

| Argument | What it does |
|---|---|
| `NAME=ID` | e.g. opus=gemini-4-neon |
| `--effort NAME=LEVEL` | the thinking level to send with that level, e.g. opus=high; 'none' sends none, 'keep' keeps the tool's own (the default) |
| `--reset` | forget your choices; use the models imr ships |

#### `imr gemini upstream`

Where requests go on to (default https://generativelanguage.googleapis.com).

```
imr gemini upstream [url] [--reset]
```

| Argument | What it does |
|---|---|
| `url` | e.g. https://generativelanguage.googleapis.com |
| `--reset` | back to the default |

### `imr serve`

The router over HTTP on 127.0.0.1, for other programs.

```
imr serve [--port PORT] [--no-warm-up]
```

| Argument | What it does |
|---|---|
| `--port PORT` | the port on 127.0.0.1 (default 4748) |
| `--no-warm-up` | load the model at the first request |

### `imr mcp`

Run the MCP server on stdin and stdout (Claude Code's plugin starts it).

```
imr mcp
```

### `imr plugin`

Add the Claude Code plugin, or remove it.

```
imr plugin ACTION
```

#### `imr plugin install`

Add the plugin to Claude Code.

```
imr plugin install [--local] [--user] [--from SOURCE] [--print]
```

| Argument | What it does |
|---|---|
| `--local` | for this project, on this machine only (.claude/settings.local.json, not shared) |
| `--user` | for every project you open (your own Claude Code settings) |
| `--from SOURCE` | owner/repo, a git URL or a folder holding the plugin (default: sherwinvishesh/Intelligent-Model-Router) |
| `--print` | print the Claude Code command; don't run it |

#### `imr plugin remove`

Remove the plugin.

```
imr plugin remove [--local] [--user] [--print]
```

| Argument | What it does |
|---|---|
| `--local` | for this project, on this machine only (.claude/settings.local.json, not shared) |
| `--user` | for every project you open (your own Claude Code settings) |
| `--print` | print the Claude Code command; don't run it |

### `imr download`

Download the model now, so the first prompt does not wait.

```
imr download
```

### `imr statusline`

The line for Claude Code's status bar (reads its JSON on stdin).

```
imr statusline [--wrap COMMAND]
```

| Argument | What it does |
|---|---|
| `--wrap COMMAND` | your own status line command: it is run with the model that answered, and imr's line is added under its output (imr setup --statusline sets this up) |

### `imr uninstall-hooks`

Remove the status line and alias that setup added.

```
imr uninstall-hooks
```

<!-- end generated: cli -->
