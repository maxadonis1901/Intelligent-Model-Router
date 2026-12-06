# Labelling (Step 2)

Two judges label every prompt with `type,complexity`: Claude `claude-sonnet-5-5` (judge A) and
OpenAI `gpt-6.2-sol` (judge B). Model facts and prices: `docs/VERIFIED.md`, "Judge models".
The code is `training/imr_training/labelling/`.

## Before you start

1. Put `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env` (copy `.env.example`). Never paste keys in chat,
   tickets or commits. `LABEL_BUDGET_USD` (default 300) is a guard on all labelling spend against a
   runaway bug; the whole job is expected at $70 to $125. `OPENAI_BUDGET_USD` and
   `ANTHROPIC_BUDGET_USD` (unset: none) cap one account if you want that; an empty account stops the
   run cleanly with exit 6 either way.
2. The prompts are in git: `dataset/questions.jsonl` and `dataset/gold.jsonl`.
3. The judge prompt must be chosen first: the bake-off tries v3, v4 and v4r on 600 prompts and locks
   the winner in `project.json` (`labelling.prompt_version`). Until then labelling refuses.
4. The easy way is two commands (see `docs/RUNBOOK.md`): `./test_labeling.sh` checks each API with
   one short prompt (`ping`), then `./start_labeling.sh` runs everything, the bake-off first if no
   prompt is locked yet, and stops with the reason when something fails.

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
| `build` | no | Combines both judges into `labels.jsonl` in the run folder. |
| `root` | no | Prints the run folder of the locked judge prompt, `artifacts/labels/<version>/`. |
| `ping --yes` | under a cent | Per judge: one short prompt through the normal API, read with the prompt version's parser, and one batch listed. OK or the reason, one line each; exit 0 or the first failure's code. Works before a lock (v4 then). Writes nothing and is not counted against the caps. What `./test_labeling.sh` runs. |
| `run --yes` | yes | Submit, collect every few minutes and retry until done, with a progress line each round. What `./start_labeling.sh` runs. |
| `finalize` | no | Flattens both judges into `dataset/labels.jsonl` and writes `docs/LABEL-REPORT.md`, spread PASS or FAIL first. The last step of `./start_labeling.sh`. |

Batches run on the providers' servers and finish within 24 hours, so you can turn the computer off.
The usual loop is `submit --yes`, then `collect` now and then until `status` shows nothing in flight,
then `retry --yes` and `build`.

## What is kept, and why a rerun is always safe

Each judge prompt version has its own run folder, and the run records its version: a folder is
never continued with another prompt (exit 9). The bake-off's runs are `artifacts/labels/bakeoff-*`.

```
artifacts/labels/<version>/
  manifest.json              the prompt version, then every batch: local id, provider id, judge,
                             model, prompt ids, status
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
- A stop always says why and what to do. Everything already done is kept; rerun the same command.

| Exit | Why | Do this |
|---|---|---|
| 3 | A spend cap would be passed | Raise that cap in `.env` only if you mean to |
| 4 | A provider did not answer: network down, rate limit, overload. `run` retries every 5 minutes for about an hour first | Check the connection, rerun |
| 5 | A batch's fate is unclear after a crash | Read the message; a person decides |
| 6 | Out of credits at a provider | Top up, rerun |
| 7 | Two batches in a row rejected (often a queue limit) | Wait, rerun; the prompts go out again |
| 8 | No judge prompt locked in `project.json`, or a paid command named another version with `--prompt-version` | Run `./start_labeling.sh`; its first step locks one. Paid runs use the locked version only |
| 9 | The run folder belongs to another prompt version | Use that version's folder, or the locked one |
| 10 | Bake-off only: no report yet (`winner`, `lock`) | Let `./start_labeling.sh` finish its first step |
| 11 | Bake-off only: NO-GO, no version won (or the judges were fake) | Nothing is locked; bring `docs/BAKEOFF-REPORT.md` to the agent |
| 12 | The provider refused the key (401), the account's access (403) or the model (404) | Fix the key in `.env` or the account, `./test_labeling.sh`, rerun |

## Label rules

- v3 replies `type,complexity`; v4 replies `type,R,S,K,A,M,overall` (five criteria from 0 to 4, then
  0 to 100); v4r adds one reason line of at most 20 words above it. Anything else does not parse.
- The judges' numbers only put prompts in order. Each judge's order (overall score, criteria breaking
  ties) gives every prompt a place from 0 to 1; the two places are averaged and ordered once more,
  and the final `complexity` is the place in that last order. The scale is fixed on the balanced
  grid of the training split, so a fifth of those prompts sits in every band; validation, test and
  the other pools are placed on the same scale. Raw answers and both places (`flat_a`, `flat_b`)
  are kept.
- Type: if the judges agree, that type. Otherwise `type` is empty, both are kept, `type_agreed` is
  false, and the row teaches complexity only (owner decision 2026-12-05; it replaced the 2026-11-27
  rule that skipped such rows).
- Rows without two valid labels are kept in `labels.jsonl` with `status` `failed` or `pending`.

## Judge settings

- Claude: `max_tokens` 24 for v3, 64 for v4, 160 for v4r, system prompt cached (5-minute TTL), thinking `between_tools` (no thinking on a single turn), no temperature
  (Sonnet 5.5 rejects non-default sampling).
- OpenAI: Responses API. The system prompt is the first `developer` message with an explicit cache
  breakpoint (`prompt_cache_options.mode` explicit), so it is read from the cache at a twentieth of
  the price; v3, v4 and v4r are 1,119, 1,528 and 1,565 tokens (`o200k_base`), over the 1,024 below which OpenAI caches nothing. `reasoning.effort` `low`
  (`none` is rejected; reasoning cannot be switched off; `OPENAI_REASONING_EFFORT=minimal` can be
  tried, then move `artifacts/labels/<version>/smoke/` into a folder beside it such as
  `artifacts/labels/old-smoke-1/`, where the caps still count it, and rerun), `text.verbosity` low, no temperature
  (unsupported), `store` false, `max_output_tokens` 1024 because the hidden reasoning counts against
  it. The visible reply is still the one or two short lines.
- Estimates price the system prompt at an assumed 75% cache hits until 200 batch replies of that judge
  are collected, then at the measured rate. The smoke test reports how many replies read the cache
  and the mean hidden reasoning tokens, and warns if nothing was cached.
  Tokens are billed as used, and the smoke test measures the real output size, which the estimates then use.
