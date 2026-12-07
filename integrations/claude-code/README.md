# Intelligent Model Router for Claude Code

This plugin lets you ask Claude Code about routing, and change it, in plain words:

- "Where would 'fix the flaky test in ci.yml' go?"
- "Why did that go to Haiku?"
- "Spend less on easy prompts."
- "Always use Opus for security work in this project."
- "Give Opus 30% of prompts."

It adds:

- **Tools** (an MCP server that `imr mcp` runs on your machine): `score_prompt`, `route_prompt`,
  `get_config`, `use_profile`, `set_tiers`, `set_type_model`. The first three only read. The others
  write a settings file and report each change and anything that overrides it.
- **A skill**, `routing-settings`, that tells Claude when to use the tools and to change only what
  you asked for. It may call the reading tools without asking you first.
- **Three subagents**, `intelligent-model-router:haiku`, `:sonnet` and `:opus`, for a task you want
  done on one model whatever the router would choose. `CLAUDE_CODE_SUBAGENT_MODEL` overrides them.

The plugin does not route your prompts by itself: `imr claude` (or the proxy) does that. The plugin
is how you look at and change what routing does without leaving Claude Code.

## Install

You need `imr` on the PATH Claude Code sees (`pipx install intelligent-model-router`), then, in your
project:

```sh
imr plugin install          # this project: .claude/settings.json, shared once committed
imr plugin install --local  # this project, this machine only
imr plugin install --user   # every project you open
```

Restart Claude Code. `imr plugin remove` (with the same flag) takes it out. Inside Claude Code,
`/plugin marketplace add sherwinvishesh/Intelligent-Model-Router` then `/plugin install
intelligent-model-router@intelligent-model-router` does the same.

## Where changes go

A change goes to this project's `.intelligent-model-router.json` (at the top of the repository) unless
you ask for your own settings ("for me", "in all my projects"); those are in your user config. A
project's file wins over your own settings, and the tool says so when that hides a change. Project
files may hold routing settings only, never the command `imr run` starts or where requests go.

Rules, fallbacks and the log are not covered by the tools: run `imr settings` for a page in your
browser where you can drag the lines between models and see what each change does.

## If the tools do not appear

- Run `imr doctor` in a terminal.
- "The routing model is not on this machine yet": run `imr download` once.
- `imr` not found: Claude Code starts the server from its own PATH. Install with pipx, then restart.
