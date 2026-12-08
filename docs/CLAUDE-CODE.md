# Using imr with Claude Code

imr sends each prompt you type in Claude Code to the model it needs: "rename this variable" to Haiku,
"why does this test fail only on CI" to Sonnet or Opus, "design the sharding for this service" to
Fable. You keep working as before; the status bar shows where each prompt went.

## Start

```sh
pipx install intelligent-model-router     # or: uv tool install intelligent-model-router
imr setup                                 # about a minute
imr claude                                # Claude Code, routed
```

`imr setup` asks a few things (a profile, or one of your own made with **Custom…**, how to route, whether to show the routed model in Claude
Code's status bar, and whether `claude` should mean `imr claude` in your shell), downloads the model
(about 840 MB, once) and shows where five sample prompts would go with your new settings. It changes
nothing outside imr's own files without asking. `imr setup --yes` takes the defaults without asking and
leaves a status line of your own as it is.

`imr claude` takes every option Claude Code does (`imr claude --resume`, `imr claude -p "fix it"`).
Claude Code's own subcommands (`imr claude mcp list`, `imr claude update`) go straight through.

Your sign-in does not change: a Claude subscription or an API key both work, and imr never stores
either. If your plan does not include a model (Fable, say), its prompts go to the next one (Opus) and
imr stops trying it for an hour.

## What you see

With the status line on, Claude Code's status bar reads:

```
imr · opus · hard 0.71 · debugging
```

the model this prompt went to, how hard it scored (0 to 1) and its type. After a fallback the model
reads `opus (fable busy)` or `opus (fable unavailable)`; when pinned, `opus (pinned)`.

Claude Code's own model name (in its header, and in a status line of your own) is the model it asked
for, not the one that answered: a prompt routed to Haiku still shows Opus there. If you have your own
status line, `imr setup` offers to wrap it (`imr setup --statusline` does it without asking): your
script runs as before, given the model that answered, and imr's line is added under it. Your script is
not changed, and `imr uninstall-hooks` puts the setting back as it was.

## While you work

```sh
imr why            # the last prompt: model, score, type and the reason in one line
imr pin opus       # every prompt to Opus for now, from the next prompt; no restart
imr unpin          # route again
imr off            # every request goes on exactly as Claude Code sent it
imr on
imr status         # is the proxy running, and the last few decisions
imr report         # where your prompts went this week, and what that saved
```

`imr why` and `imr report` need the decision log: `imr config set log.enabled true`. The log keeps the
scores and the reason, not your prompts.

From inside Claude Code you can ask instead: "where would 'add a retry to the uploader' go?", "spend
less on easy prompts", "always use Opus for security work here". That needs the plugin; see
[the plugin's page](../integrations/claude-code/README.md) and `imr plugin install`.

## What is routed and what is not

- **Each prompt you type in the main conversation is routed.** The rest of that task (tool calls,
  their results, a compaction, Claude Code retrying) stays on the same model, so a task never changes
  model halfway and its prompt cache stays warm.
- **Short follow-ups keep the task's level.** "continue" or "now add tests" are not scored as trivial
  on their own.
- **A conversation moves to a cheaper model only when that pays.** It is cached for the model it is
  on; a weaker model would read it all again at full price. Moving up is immediate.
- **These go on unchanged:** subagents (Claude Code or the agent's own file picks their model),
  Claude Code's background calls (titles and the like), token counting, and every request while
  routing is off.
- **Only the model changes**, and the effort Claude Code would send to that model. Your messages, the
  system prompt and the tools are never touched.
- Claude Code's own model choice (`/model`, `--model`) is replaced for typed prompts while routing is
  on. To choose yourself, `imr pin` a model or `imr off`.

## Modes

`imr config set mode …` (or `imr setup --mode …`):

| Mode | What happens |
|---|---|
| `proxy` (default) | Claude Code talks to a small proxy on your machine, which routes every prompt you type. |
| `shadow` | The proxy changes nothing. It logs what it would have done; `imr report` shows what that would have saved. A way to see it before trusting it. |
| `launcher` | No proxy: imr routes the first prompt (`imr claude "…"`, or it asks for one) and starts Claude Code with `--model` for the whole session. |

## The proxy

`imr claude` starts the proxy when it is not running and points this Claude Code at it with
`ANTHROPIC_BASE_URL`. Only that Claude Code uses it; a `claude` started some other way does not.

- It listens on `127.0.0.1:4747` only (`proxy.port`). Web pages cannot use it: any request from a
  browser is refused.
- It loads the model on the first prompt (a few seconds), then scores a prompt in well under a tenth
  of a second on a recent Mac GPU, and lets the model go after 15 quiet minutes (`proxy.idle_minutes`).
- If routing fails for any reason, the request goes on unchanged, so Claude Code keeps working. If the
  API cannot be reached, Claude Code shows its usual error and retries.
- Settings files are read again within two seconds of a change; no restart.
- `imr proxy status`, `imr proxy stop`, `imr proxy restart`. Its log is in the file
  `imr config path` shows.

## When something is wrong

`imr doctor` checks everything (imr, the model, Claude Code, the proxy, your settings, the status
line) and says what to do about each problem. `imr doctor --load` also loads the model and times one
prompt.

| You see | Do |
|---|---|
| The status bar says `imr · proxy not running` | Start Claude Code with `imr claude`, or run `imr proxy start`. |
| `ANTHROPIC_BASE_URL is set to …` | You already send Claude Code somewhere else. `imr config set proxy.upstream <that address>` makes the proxy send there. |
| `CLAUDE_CODE_USE_BEDROCK is set` (or Vertex) | The proxy routes the Anthropic API only. `imr route "…"` still tells you which model a prompt needs. |
| `The routing model is not on this machine yet` | `imr download`. |
| A prompt went somewhere surprising | `imr why` says why. `imr route -v "…"` shows every step. |

## Undo

```sh
imr uninstall-hooks        # takes out the status line and the alias setup added; nothing else
pipx uninstall intelligent-model-router
```

Your settings, the log and the downloaded model stay until you delete them; `imr config path` says
where they are.
