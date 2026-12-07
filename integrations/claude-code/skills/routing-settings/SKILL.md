---
name: routing-settings
description: See or change how Intelligent Model Router picks a Claude model for each prompt. Use when the person asks which model a prompt would go to, why a prompt went to a model, to spend less or get more quality, to change the profile or the share of prompts each model gets, or to always use (or never use) a model for a kind of work such as debugging or security.
allowed-tools: mcp__plugin_intelligent-model-router_imr__get_config mcp__plugin_intelligent-model-router_imr__route_prompt mcp__plugin_intelligent-model-router_imr__score_prompt
---

# Routing settings

Intelligent Model Router scores each prompt the person types (its type, such as `debugging` or
`architecture_planning`, and a complexity from 0 to 1) and sends it to the model it needs: easy prompts to a
small, cheap model, hard ones to the strongest. The scoring runs on this machine.

The `imr` MCP tools read and change those settings. Reading is free and safe. Changing writes a
settings file, so change only what the person asked for.

## Reading

- `get_config` shows the settings in effect here: the profile, the tiers, each type's own setting,
  rules, fallbacks, the known models and the two settings files. Call it before any change.
- `route_prompt` says where a prompt would go and which setting decided. Use the person's exact words.
- `score_prompt` gives only the type and the complexity.

To answer "why did that go to Haiku?", run `route_prompt` on the prompt and explain the `reason`.

## Changing

1. Call `get_config`. Note the current value of what will change.
2. Pick the smallest change that does what was asked:

   | The person says | Call |
   |---|---|
   | "spend less", "save money" | `use_profile` with `save-money` (or `max-savings` for the most) |
   | "best quality", "stop using Haiku so much" | `use_profile` with `best-quality` |
   | "give Opus 30% of prompts" | `set_tiers` with all the shares, weakest first, adding up to 100% |
   | "always use Opus for security" | `set_type_model` with `type: security`, `model: opus` |
   | "never use Haiku for debugging" | `set_type_model` with `type: debugging`, `min_model: sonnet` |
   | "debugging back to normal" | `set_type_model` with `type: debugging`, `reset: true` |

   `set_tiers` takes the whole list. To move one share, keep the others in the same proportion and
   say what changed.
3. Scope: `project` (the default) writes this project's settings file, which everyone working in the
   project shares once it is committed. Use `user` only when the person asks for their own settings,
   everywhere ("for me", "in all my projects"). A project's file wins over the person's own.
4. After saving, tell the person the `changes` lines from the result, in plain words, and any
   `warnings`. A warning that another file "wins over this change" means the change will not take
   effect until that file's setting is removed: say which file.
5. When useful, run `route_prompt` on one of their recent prompts to show the effect.

To undo, make the same call with the old value from step 1, or `reset: true` for a type.

Profiles change the tiers, every type setting, the default model and the unsure setting at once; the
result lists what was cleared. Mention that before switching if the person had their own tiers.

For anything these tools do not cover (rules, fallbacks, the log), or to drag the lines and see the
effect on sample prompts, suggest running `imr settings` in a terminal. It opens a page in the browser.

## Running a task on one model

This plugin also has three subagents, for work the person wants done on a particular model whatever
the router would choose: `intelligent-model-router:haiku` (small, clear tasks),
`intelligent-model-router:sonnet` (everyday coding) and `intelligent-model-router:opus` (hard
problems). An environment variable `CLAUDE_CODE_SUBAGENT_MODEL` overrides their models.

## When the tools fail

- "The routing model is not on this machine yet": the person runs `imr download` in a terminal.
- "The settings have problems": show the list; `imr settings` or `imr config show` fixes them.
- The tools are missing: `imr` is not on the PATH Claude Code sees. `pipx install
  intelligent-model-router` puts it there, then restart Claude Code.
