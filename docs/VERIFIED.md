# Verified facts

Each fact from the brief's B6 (and anything else relied on), checked against the tool or official
source, with the date and how.

## Package names (2026-11-25, IMR-47)
| Name | Registry | Result | How |
|---|---|---|---|
| `intelligent-model-router` | npm | free (404) | `npm view intelligent-model-router` |
| `intelligent-model-router` | PyPI | free (404) | `GET https://pypi.org/pypi/intelligent-model-router/json` |
| `intelligent_model_router` | PyPI | free (404, same normalised name) | as above |
| `imr` | npm | **taken** (`imr@1.0.0`) | `npm view imr` |

`imr` is only our command alias, not a package name, so it does not block us. A user who also
has the npm package `imr` installed globally would have two `imr` commands; the long name
`intelligent-model-router` always works. PyPI can still refuse a free-looking name that is too similar to
an existing project; that is only known when the name is claimed.

## Clara (2026-11-25, Step 0)
| Brief says | Found | How |
|---|---|---|
| Package `clara-ipm`, command `clara`, Node 22+ | True: `clara-ipm@0.1.0`, bins `clara` and `clara-ipm`, `engines.node >=22` | `npm view clara-ipm` |
| Checks run only after a person runs `clara trust` | `clara help verify`: "The commands run only once they are trusted" | help text |
| 18 MCP tools incl. the eleven named | True: 18 listed in the bundled `plugin/skills/clara/tools.md`, all eleven present | package files |
| `review.mode` can make checks approve | `gates` is one of `human`, `agent`, `gates` | `dist/schemas/config.schema.json` |
| `clara serve` | Agents cannot start it: "the page acts for a person" | `clara help serve` |

## Judge models (2026-11-25, IMR-28)
| Fact | Found | How |
|---|---|---|
| Claude judge | `claude-sonnet-5-5`: $2 input / $10 output per 1M tokens; Message Batches cost half ($1 / $5) | claude-api reference (bundled skill, models and pricing tables) |
| Claude: thinking off | `thinking={"type":"between_tools"}` gives no thinking for a single tool-free turn; `{"type":"disabled"}` returns HTTP 400 on Sonnet 5.5 | claude-api reference |
| Claude: sampling | Sonnet 5.5 rejects non-default `temperature`/`top_p`/`top_k` (HTTP 400), so none are sent | claude-api reference |
| Claude batches | up to 100,000 requests or 256 MB per batch; most finish within an hour, all within 24 h; results kept 29 days; results arrive in any order (key by `custom_id`) | claude-api reference (batches) |
| Claude token counts | `client.messages.count_tokens(model, system, messages).input_tokens` | claude-api reference |
| OpenAI judge | `gpt-6.2-sol`: $2 input / $10 output per 1M tokens, Batch $1 / $5. The same price point as Sonnet 5.5; OpenAI calls it the "go-to model for everyday work" | https://developers.openai.com/api/docs/models/gpt-6.2-sol.md and https://developers.openai.com/api/docs/pricing.md |
| OpenAI: lowest reasoning | `gpt-6.2-sol` rejects `reasoning.effort: "none"`; the migration guide says to use `low` in place of `none` or `minimal`. We send `low` | https://developers.openai.com/api/docs/guides/reasoning.md, https://developers.openai.com/api/docs/guides/latest-model.md |
| OpenAI: sampling | `temperature`, `top_p` and `top_logprobs` are unsupported on GPT-6.2 models (omit them) | latest-model guide |
| OpenAI: output limit | reasoning tokens count against `max_output_tokens`; hitting it gives `status: "incomplete"`, possibly with no visible text, still billed. So the OpenAI limit is larger than the Claude one | reasoning guide |
| OpenAI batches | up to 50,000 requests and 200 MB per input file, one model per file, `completion_window: "24h"`, endpoint `/v1/responses`; failed and expired requests go to `error_file_id`; completed requests of an expired batch are billed and returned | https://developers.openai.com/api/docs/guides/batch.md |

The brief asks for temperature 0 "where supported": neither judge supports it, so the judges run at their default sampling.
