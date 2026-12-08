# The router libraries: the idea, the competition, and how to be clearly better

Status: the idea as written before the library was built, kept as a record. What shipped is in
`README.md`, and what is still to come is in `docs/ROADMAP.md`. Some names here changed on the way:
shadow mode, for example, is `imr setup --mode shadow`, not an `imr shadow` command.

## The one-line pitch

A router that runs on your machine, reads each prompt like a person would, and sends it to the
cheapest model that will do it well. It proves its choices on your own traffic before it changes
anything, and it never breaks your prompt cache.

## What exists today

Read in December 2026. Download and star counts are as shown on the pages then.

| Router | How it decides | Where it runs | What it lacks |
|---|---|---|---|
| `switch-ai` (npm) | Keywords and prompt length, as a proxy | Local | Understanding: "fix the typo" and "fix the race" look alike. About 31 downloads a week. |
| claude-code-router (about 38k stars) and its forks such as `ccr` | Rules the user writes: background tasks, long context, "think" mode, web search | Local proxy for Claude Code | Any reading of the prompt itself; the rules route by situation, not by difficulty. |
| RouteLLM (LMSYS) | A learned strong-or-weak choice, trained on Chatbot Arena preferences | Local | A task type, more than two models, a score that means anything in between. |
| NVIDIA prompt task and complexity classifier | DeBERTa: task type and several complexity measures | Local | A router around it; complexity is raw and bunched, not spread over the scale. |
| Arch-Router (Katanemo) | A 1.5B model matches the prompt to routes the user describes in words | Local or their gateway | A notion of difficulty: it routes by topic and action, not by how hard. |
| semantic-router (Aurelio) | Embedding similarity to example sentences per route | Local | Difficulty; each route needs hand-written examples. |
| LiteLLM auto routing | semantic-router inside the LiteLLM proxy | Self-hosted proxy | Same as semantic-router. |
| OpenRouter Auto | Not Diamond's router picks among OpenRouter's models | Hosted | Privacy (the prompt goes to a third party), control, a local option. |
| Not Diamond | A trained router, also custom-trained on your data | Hosted | The same; paid. |
| Requesty | A gateway with smart routing and fallbacks | Hosted | The same. |
| GitHub Copilot "Auto", Cursor "Auto" | The vendor picks a model | Inside the product | Any say in the matter, or a view of why. |
| Weave Router, NadirClaw, `@metaharness/router` | Small newer projects found in the search | Mixed | Not studied in depth; none showed a published evaluation. |

## Six gaps none of them closes

1. **No understanding, or no difficulty.** Rule and keyword routers do not read the prompt. Learned
   ones read it for topic (Arch-Router, semantic-router) or give a two-way choice (RouteLLM).
   None gives a type and a difficulty together.
2. **Scores that mean nothing.** A threshold of 0.6 on a raw classifier score says nothing about how
   much traffic goes where. Ours is flat by construction: 0.8 means "harder than 80% of a balanced mix
   of prompts", so a threshold is a share of traffic you can reason about.
3. **No proof.** None of those read publishes how its choices track real difficulty or what routing
   costs in quality. Our model report does both, against prompt length and random, on questions the
   model never saw.
4. **Blind to the conversation.** Each prompt is routed on its own. A follow-up ("now add tests") is
   scored as trivial although it continues hard work; a tool turn gets routed at all.
5. **Blind to the cache.** Switching model mid-conversation throws away the prompt cache, which is
   kept per model. None of them weighs that cost.
6. **Hosted or nothing.** The routers that learn from data mostly need your prompts on their servers.

## What we build

### The core (Python first, npm the same by test vectors)

- **Local, small, fast.** The ONNX model, quantised; no PyTorch; no network after the first download;
  no prompt ever leaves the machine. Target: under 30 ms a prompt on a laptop CPU for the quantised
  model (to be measured, not promised).
- **One answer, explained.** `route()` returns the type, the flat complexity, the band, the chosen
  model and the reason in words ("debugging, 0.71 hard: above your 0.65 line for sonnet").
- **Thresholds as traffic shares.** Because the score is flat, `init` can ask "what share of your
  prompts should go to the cheap model?" and set the line from the answer.

### What makes it better than the field

1. **Conversation-aware.** A session keeps its model unless a new prompt is clearly harder (a step up
   is allowed, a step down waits for a new task). Short follow-ups inherit the session's level. Tool
   results and tool-call turns are never routed.
2. **Cache-aware switching.** Before a switch in a long conversation it compares what the cache saves
   with what the cheaper model saves. Moving the whole context to a new model costs about 1.25 times
   its input price once (a cache write), against a tenth of the old model's price (a cache read). A
   step down mid-conversation pays only when the cheaper model's input price is under about 8% of the
   current one's (1.25 x p_small < 0.1 x p_big). The router does the arithmetic with the real token
   count and says when it holds back.
3. **Shadow mode first.** `imr shadow` routes your real traffic for a week without changing anything
   and then reports: the share each model would have got, the money it would have saved, and the
   prompts it would have sent down, to read. You switch it on only after reading that.
4. **Your own evaluation in one command.** `imr test my-prompts.jsonl` shows the spread, the share per
   model and the cheapest-routed examples. With outcomes attached (pass or fail, thumbs), it draws the
   same cost-against-quality curve as our model report, on your data.
5. **Escalation on failure.** Optional signals push the next turn one tier up: a failing test run in
   an agent loop, the user saying it is wrong, a refusal. Never down.
6. **Thinking-aware.** A turn that needs extended thinking stays on a model that supports it; thinking
   blocks are never sent to a model that cannot take them.
7. **Per-type settings are opt-in.** Simple mode is complexity lines only. Types add "security always
   goes to the best model" without touching the rest.
8. **Budgets.** A daily or monthly spend line after which the router moves its lines down, with a
   report of what that changed.
9. **Honest uncertainty.** Where the type confidence is low, the configured `unsure` action applies.
   The model gives a calibrated type confidence; a complexity confidence would need a second output
   or an ensemble, and is listed as open below.
10. **Long prompts said plainly.** When a prompt is longer than the model reads, the answer says `cut`,
    and a config line can send cut prompts one tier up.
11. **Explain any decision afterwards.** Every decision is logged locally (score, model, reason, no
    prompt text unless asked), so `imr why <id>` answers "why did this go to Haiku?".
12. **Stable contract for other programs.** `route --json` from stdin, a local HTTP server, an MCP
    server; the same answers from Python and npm, proven by shared test vectors.
13. **Adapters where people already are.** An OpenAI-compatible and Anthropic-compatible local proxy
    (point `ANTHROPIC_BASE_URL` or `OPENAI_BASE_URL` at it), a LiteLLM router plug-in, middleware for
    the Vercel AI SDK, and a LangChain runnable.
14. **Savings report.** A weekly summary from the local log: prompts per model, estimated spend
    against "everything on the best model", and the ten most expensive decisions to check.
15. **Model-agnostic.** The model knows nothing about providers. Model names, prices and context
    sizes live in config, with presets that are easy to update when new models ship.

## Claude Code: what is possible and what is not

Checked against the Claude Code documentation in December 2026.

- **No hook can change the model of the current turn.** A `UserPromptSubmit` hook can read the
  prompt and add context, so it can *suggest* (`this looks expert-level: /model opus`) but not switch.
- **A launcher can.** `imr run "<prompt>"` scores the first prompt and starts `claude --model ...`.
  One model per session keeps the cache, at the cost of judging the session by its first prompt.
- **Subagents can.** A subagent's model is set in its definition, so per-tier subagents let the main
  session hand a self-contained task to the right tier. A skill tells Claude when to do that.
- **The Agent SDK can.** A program built on the SDK can change the model between turns; the router
  plugs in there with cache-aware switching.
- **A gateway can.** The local proxy above, set as Claude Code's base URL, chooses per request. It must
  respect the cache arithmetic and never split one turn's tool calls across models.

## Risks and how each is handled

| Risk | Handling |
|---|---|
| Losing the prompt cache costs more than routing saves | Cache-aware switching; sessions are sticky by default |
| Follow-ups ("continue", "fix it") scored as trivial | Inherit the session's level unless clearly harder |
| Tool turns and thinking blocks routed wrongly | Never routed; thinking stays on a thinking model |
| Privacy | Local by default; the log keeps scores, not text, unless asked |
| The score is wrong on someone's traffic | Shadow mode, `imr test`, escalation on failure |
| Model names and prices go stale | Config and presets, never in the model |

## Open questions for later

- A complexity confidence (an ensemble of the last layers, or a second head).
- Learning from a user's outcomes without sending them anywhere: a small local adjustment on top of
  the flat score.
- Whether quantisation keeps the order: the parity tests compare the quantised and full models'
  ranks, not only their answers.
