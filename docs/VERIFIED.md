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

## Judge models (2026-11-25, IMR-28)
| Fact | Found | How |
|---|---|---|
| Claude judge | `claude-sonnet-5-5`: $2 input / $10 output per 1M tokens; Message Batches cost half ($1 / $5) | claude-api reference (bundled skill, models and pricing tables) |
| Claude: thinking off | `thinking={"type":"between_tools"}` gives no thinking for a single tool-free turn; `{"type":"disabled"}` returns HTTP 400 on Sonnet 5.5 | claude-api reference |
| Claude: sampling | Sonnet 5.5 rejects non-default `temperature`/`top_p`/`top_k` (HTTP 400), so none are sent | claude-api reference |
| Claude batches (not used since 2026-12-05) | up to 100,000 requests or 256 MB per batch; most finish within an hour, all within 24 h; results kept 29 days; results arrive in any order (key by `custom_id`) | claude-api reference (batches) |
| Claude token counts | `client.messages.count_tokens(model, system, messages).input_tokens` | claude-api reference |
| OpenAI judge | `gpt-6.2-sol`: $2 input / $10 output per 1M tokens, Batch $1 / $5. The same price point as Sonnet 5.5; OpenAI calls it the "go-to model for everyday work" | https://developers.openai.com/api/docs/models/gpt-6.2-sol.md and https://developers.openai.com/api/docs/pricing.md |
| OpenAI: lowest reasoning | `gpt-6.2-sol` rejects `reasoning.effort: "none"`; the migration guide says to use `low` in place of `none` or `minimal`. We send `low` | https://developers.openai.com/api/docs/guides/reasoning.md, https://developers.openai.com/api/docs/guides/latest-model.md |
| OpenAI: caching (2026-11-28) | On by default for GPT-5.6 and later from 1,024 visible input tokens. GPT-6.2 models put top-level `instructions` after `input` and bill them uncached on every request; reusable text belongs in the first `developer` message. A static developer message is not its own breakpoint, so mark one with `prompt_cache_breakpoint: {"mode": "explicit"}`; `prompt_cache_options.mode: "explicit"` stops OpenAI writing through the dynamic prompt. Usage: `input_tokens_details.cached_tokens` (reads) and `cache_write_tokens` (writes), both inside `input_tokens` | https://developers.openai.com/api/docs/guides/prompt-caching.md, latest-model.md, text.md |
| OpenAI: cache prices | `gpt-6.2-sol` cached input $0.10 per 1M (0.05x), 30-minute cache write $2.50 (1.25x); the Batch table lists cached input $0.05. No page says in words that cache hits apply inside batches | model page and pricing page above |
| OpenAI: `minimal` effort, verbosity | Not documented either way for `gpt-6.2-sol` (only `none` is said to be rejected). `text.verbosity: "low"` appears in OpenAI's own `gpt-6.2-sol` examples | reasoning guide, prompt-caching guide |
| Claude: cache minimum | Sonnet 5.5 caches from 512 tokens | claude-api reference (prompt caching) |
| OpenAI: sampling | `temperature`, `top_p` and `top_logprobs` are unsupported on GPT-6.2 models (omit them) | latest-model guide |
| OpenAI: output limit | reasoning tokens count against `max_output_tokens`; hitting it gives `status: "incomplete"`, possibly with no visible text, still billed. So the OpenAI limit is larger than the Claude one | reasoning guide |
| OpenAI batches (not used since 2026-12-05) | up to 50,000 requests and 200 MB per input file, one model per file, `completion_window: "24h"`, endpoint `/v1/responses`; failed and expired requests go to `error_file_id`; completed requests of an expired batch are billed and returned | https://developers.openai.com/api/docs/guides/batch.md |

The brief asks for temperature 0 "where supported": neither judge supports it, so the judges run at their default sampling.

## Laya (2026-11-25, IMR-35)
Checked on `laya==0.5.4` (installed in `.venv`, `laya-train --help` run) by reading its source, plus the
base checkpoint's config on the Hub. Line numbers refer to the 0.5.4 wheel.

| Question | Found | How |
|---|---|---|
| Training format | JSONL rows `{state, questions, gold}` or `{state, questions, expected}`; several questions per row share one tokenised state. Question types `choice`, `score`, `noul` (yes/no); each needs `instructions` and `criteria` | `train.py:320-361`, `common.py:19`, `agent.py:1114-1196` |
| Score levels | K = `len(criteria)`, chosen by us. A target is on the level scale [0, K-1]; a fractional value is split linearly between the two neighbouring levels. Inference returns the expected value over level probabilities, also on [0, K-1] | `train.py:255-263`, `agent.py:1505` |
| Soft targets | Yes, for both. `gold[qid].probabilities`: label → p for `choice`, `"0".."K-1"` → p for `score`; renormalised | `train.py:167-193` |
| Calibration | Temperature scaling per question type (and per option-count bucket with ≥ 2000 items), fitted on 10% of training items (max 400), clamped to [0.5, 5]. The held-out slice is per item, not per prompt | `train.py:108-109, 474-488, 1017, 1138`, `calibrate.py:41-43`, `common.py:1033` |
| Flags | `--data --eval --out --base --epochs(4) --micro-batch(8) --grad-accum(8) --encoder-lr(2.5e-5) --head-lr(1e-4) --loss {rlcd,soft-ce} --label-smoothing --shuffle-options --freeze-encoder --device --seed --max-len --head-max-len --dry-run` | `laya-train --help` |
| MPS | Yes: `--device auto` picks cuda, then mps. AMP only on CUDA. Torch 2.15 in `.venv` reports MPS available | `train.py:528-537, 657`; `torch.backends.mps.is_available()` |
| Checkpoints and resume | `checkpoint_latest/` after every epoch. **No resume**: optimizer and scheduler state are not saved, weights are saved in fp16 | `train.py:595, 1125-1130` |
| `--dry-run` | Builds items and prints stats without training; still downloads the base weights if they are not cached | `train.py:560-561, 1282-1331` |
| Truncation | **Keeps the start only** for string states (`state_ids[:room]`), `max_len` 512, `head_max_len` 192. 15 options overflow the head budget and are cut to 11 tokens each; identical options are dropped | `common.py:205, 245-258`, `train.py:290, 309-310` |
| Base model | `convaiinnovations/laya`: encoder `answerdotai/ModernBERT-large` (28 layers, hidden 1024), `max_len` 512, `head_max_len` 192, bf16. Licence `apache-2.0` (model card) | `rl_agent_config.json` and `encoder/config.json` at the reviewed revision; `HfApi.model_info` |
| Revision | Hub head is `246177e5…`; Laya's own reviewed SHA is `55cf4c4ebb4ebe31b2550e8bdf3bd21b99753851`, but `laya-train` does not pin a revision. We pin the reviewed SHA by downloading it ourselves and passing the local path as `--base` | `revisions.py:28-30`, `train.py:558-564` |
| Export | **No built-in ONNX export** (the runtime refers to an `export_onnx.py` that is not shipped). The ONNX runtime expects inputs `input_ids`, `attention_mask` (int64 [N,L]), `marker_pos` int64 [N,K], `marker_mask` bool [N,K], `qtype` int64 [N]; outputs `logits`, `act_logits` | `onnx_agent.py:54-73, 194-202, 849` |
| Inference | `laya.load(path)` then `agent.predict(state, questions)` → `answers[qid]` with `choice`/`score`, `probabilities`, `confidence` | `agent.py:1494-1522, 2129, 2237` |

**What this means for the plan** (decision recorded in `docs/DECISIONS.md`):
- Score K: five levels, one per rubric band. The 0–1 label becomes `complexity × 4` as `expected` (split
  between neighbouring levels), and the judges' two values become a two-level soft target. Output `score` = expected level ÷ 4.
- Type disagreement without a resolved label trains as a 50/50 `probabilities` target over the two judges' types (the spec's split target).
- Truncation: we cut each prompt to start + end ourselves so it fits the state budget, so Laya's head-only
  cut never fires. The same function runs at inference in both libraries.
- Resume and ONNX export are ours to write: a training driver that saves optimizer state, and an exporter
  matching the input names above.

## Codex and Antigravity (2026-12-22)

Read in the makers' docs and in Codex's source. Nothing here was run with the real tools.

| Fact | Found | How |
|---|---|---|
| Codex: own provider | `[model_providers.<id>]` with `base_url`, `env_key` or `requires_openai_auth`; `wire_api` is `responses` only; requests go to `{base_url}/responses` | Codex config reference; `codex-rs/model-provider` |
| Codex: ChatGPT sign-in on an own provider | `requires_openai_auth = true` sends the ChatGPT token and account header to that provider. No check of the host was found; `codex_http_client` and `login/src/auth` were not read | `codex-rs/model-provider/src/provider.rs`, `auth.rs`, `bearer_auth_provider.rs` |
| Codex: `-c` options | Values are TOML, inline tables included; those before `exec` and `resume` apply | `codex-rs/utils/cli/src/config_override.rs` |
| GPT prices per 1M tokens (input / cached / output) | Luna 0.10 / 0.01 / 0.50, Terra 1 / 0.05 / 5, Sol 2 / 0.10 / 10, Astra 8 / 0.40 / 40; above 272,000 input tokens the whole request costs 2x input, 1.5x output | OpenAI model and pricing pages |
| Antigravity: gateway | `gateway` in `~/.antigravity/settings.json`, or `AGY_LLM_GATEWAY_*`; app 2.15.0+, `agy` 1.2.15+; protocol `genai`; cannot be combined with a Google sign-in | Google Cloud, "Connect to an enterprise gateway" |
| Antigravity: a plain `http://127.0.0.1` gateway | **Not confirmed**: only https examples, no rule either way | as above |
| Gemini prices per 1M tokens (input / cached / output) | 3.5 Flash-Lite 0.30 / 0.03 / 2.50, Helium 1.50 / 0.075 / 7.50, Neon 3 / 0.15 / 15, Carbon 4 / 0.20 / 20 | Gemini API pricing page |
