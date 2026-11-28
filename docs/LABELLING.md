# Labelling (Step 2)

Two judges label every prompt with `type,complexity`: Claude `claude-sonnet-5-5` (judge A) and
OpenAI `gpt-6.2-sol` (judge B). Model facts and prices: `docs/VERIFIED.md`, "Judge models".
The code is `training/imr_training/labelling/`.

## Before you start

1. Put `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env` (copy `.env.example`). Never paste keys in chat,
   tickets or commits. `LABEL_BUDGET_USD` (default 80) is the hard cap for all labelling spend;
   `OPENAI_BUDGET_USD` (default 50) and `ANTHROPIC_BUDGET_USD` (unset: none) cap each account.
2. The prompts are in git: `dataset/questions.jsonl` and `dataset/gold.jsonl`.
3. The easy way is `./start_labeling.sh` then `./finish_labeling.sh` (see `docs/RUNBOOK.md`).

Run every command from the repo root with the project's virtual environment:

```sh
.venv/bin/python -m imr_training.labelling <command>
```

## Commands

| Command | Spends money | What it does |
|---|---|---|
| `status` | no | Per judge: prompts labelled, in flight, waiting for a retry, failed, not yet sent. Batches by state. Spend so far, in-flight estimate, cap. Reads local files only. |
| `estimate` | no | Counts real input tokens with each provider's counting endpoint (cached in `tokens/`) and prices what a `submit` would send at batch rates. Writes `artifacts/labels/estimate.json`. |
| `smoke --yes` | yes, about 115 calls per judge | Gate 2. Labels 115 training prompts (one per type and level) with the normal API and writes `smoke/report.json`: model ids, both distributions, Spearman, mean absolute gap, type agreement, share of `other`, spread warnings (one band over 45%, fewer than four bands), ten examples, and the full-run estimate. |
| `submit --yes` | yes | **Submit missing.** Creates batches of about 2,000 for prompts that have no valid label and no batch in flight, at most 4 batches in flight per judge (`labelling.max_in_flight`). Refuses if the whole remaining run would pass the cap, or if spend so far, in-flight estimates and the new estimate would pass the cap. |
| `collect` | no | **Collect finished.** Downloads every finished batch into its own file. Batches still running are left alone. |
| `retry --yes` | yes, a few calls | One synchronous retry for each prompt whose batch reply did not parse. A second failure marks the prompt failed. |
| `build` | no | Combines both judges into `artifacts/labels/labels.jsonl`. |
| `run --yes` | yes | Submit, collect every few minutes and retry until done, with a progress line each round. What `./start_labeling.sh` runs. |
| `finalize` | no | Writes `dataset/labels.jsonl` and `docs/LABEL-REPORT.md`. What `./finish_labeling.sh` runs. |

Batches run on the providers' servers and finish within 24 hours, so you can turn the computer off.
The usual loop is `submit --yes`, then `collect` now and then until `status` shows nothing in flight,
then `retry --yes` and `build`.

## What is kept, and why a rerun is always safe

```
artifacts/labels/
  manifest.json              every batch: local id, provider id, judge, model, prompt ids, status
  batches/<judge>/<id>.jsonl one file per finished batch, with every raw provider response
  retries/<judge>.jsonl      the synchronous retries
  smoke/<judge>.jsonl        the smoke test replies; smoke/report.json the Gate 2 report
  tokens/<judge>.jsonl       input-token counts
  estimate.json              the last estimate
  labels.jsonl               the combined labels
```

- A batch is written to the manifest as `creating` before the provider is called, then gets its
  provider id. If the computer dies in between, the next `submit` looks the batch up at the provider
  (OpenAI: by the metadata we attach; Anthropic: by creation time and request count) and adopts it
  instead of creating another. If it cannot tell for sure, it stops and asks a person.
- A prompt's state is derived from these files every time. A prompt in a running batch, or one that
  already has a reply, is never sent again. Requests that expired or were cancelled without running go
  into a later batch.
- Spend is computed from the usage the providers report, so a download that is repeated after a crash
  is never counted twice.
- Network trouble, rate limits and server errors stop the command without recording anything for the
  prompt involved. Rerun the same command later.
- Out of credits at either provider stops with exit code 6 and says so; top up and rerun.
- A batch the provider rejects (for example a queue limit) is shown with the reason and its prompts go
  out again; two rejections in a row for one judge stop with exit code 7.

## Label rules

- The reply must be exactly one line, `type,complexity`, with a listed type and an integer from 0 to 100.
- `complexity = (a + b) / 200`. Both raw values are kept.
- Type: if the judges agree, that type. Otherwise `type` is empty, both are kept, `type_agreed` is
  false, and the row is skipped in training and evaluation (owner decision, 2026-11-27).
- Rows without two valid labels are kept in `labels.jsonl` with `status` `failed` or `pending`.

## Judge settings

- Claude: `max_tokens` 24, system prompt cached (5-minute TTL), thinking `between_tools` (no thinking on a single turn), no temperature
  (Sonnet 5.5 rejects non-default sampling).
- OpenAI: Responses API. The system prompt is the first `developer` message with an explicit cache
  breakpoint (`prompt_cache_options.mode` explicit), so it is read from the cache at a twentieth of
  the price; it is 1,120 tokens because OpenAI caches nothing under 1,024. `reasoning.effort` `low`
  (`none` is rejected; reasoning cannot be switched off; `OPENAI_REASONING_EFFORT=minimal` can be
  tried, then delete `artifacts/labels/smoke/` and rerun), `text.verbosity` low, no temperature
  (unsupported), `store` false, `max_output_tokens` 1024 because the hidden reasoning counts against
  it. The reply is still only `type,complexity`.
- Estimates price the system prompt at an assumed 75% cache hits until 200 batch replies of that judge
  are collected, then at the measured rate. The smoke test reports how many replies read the cache
  and the mean hidden reasoning tokens, and warns if nothing was cached.
  Tokens are billed as used, and the smoke test measures the real output size, which the estimates then use.
