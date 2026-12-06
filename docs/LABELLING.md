# Labelling (Step 2)

Two judges label every prompt with `type,complexity`: Claude `claude-sonnet-5-5` (judge A) and
OpenAI `gpt-6.2-sol` (judge B). Model facts and prices: `docs/VERIFIED.md`, "Judge models".
The code is `training/imr_training/labelling/`.

## Before you start

1. Put `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env` (copy `.env.example`). Never paste keys in chat,
   tickets or commits. There is no spend cap: everything is sent and what was paid is reported
   from the providers' usage. An empty account stops the run cleanly with exit 6.
2. The prompts are in git: `dataset/questions.jsonl` and `dataset/gold.jsonl`.
3. The judge prompt must be chosen first: the bake-off tries v3, v4 and v4r on 600 prompts and locks
   the winner in `project.json` (`labelling.prompt_version`). Until then labelling refuses (exit 8).
4. The easy way is four scripts (see `docs/RUNBOOK.md`): `./test_labeling.sh` checks each API with
   one short question (`ping`); `./start_bakeoff.sh` locks the judge prompt; `./start_labeling.sh`
   labels every question and is simply run again if it stops; `./finalize_labeling.sh` writes the
   final labels and pushes them.

Run every command from the repo root with the project's virtual environment:

```sh
.venv/bin/python -m imr_training.labelling <command>
```

## Commands

| Command | Spends money | What it does |
|---|---|---|
| `status` | no | Per judge: questions with a usable answer, waiting for a second try, failed, not yet asked. Questions done, and spend so far per judge. Reads local files only. |
| `run --yes` | yes | **Label every open question.** One question at a time, both judges at once, through the normal API. Saved every 25 questions and on any stop, with a progress line each save. Then `build`. What `./start_labeling.sh` runs. |
| `build` | no | Combines both judges into `labels.jsonl` in the run folder. |
| `root` | no | Prints the run folder of the locked judge prompt, `artifacts/labels/<version>/`. |
| `ping --yes` | under a cent | Per judge: one short question through the normal API, read with the prompt version's parser. OK or the reason, one line each; exit 0 or the first failure's code. Works before a lock (v4 then). Writes nothing. What `./test_labeling.sh` runs. |
| `finalize` | no | Flattens both judges into `dataset/labels.jsonl` and writes `docs/LABEL-REPORT.md`, spread PASS or FAIL first. What `./finalize_labeling.sh` runs, after checking every question is done. |

The bake-off has its own commands (`.venv/bin/python -m imr_training.labelling.bakeoff`: `sample`,
`run --yes`, `status`, `report`, `winner`, `lock`); `./start_bakeoff.sh` runs them in order.

## What is kept, and why a rerun is always safe

Each judge prompt version has its own run folder, and the run records its version: a folder is
never continued with another prompt (exit 9). The bake-off's runs are `artifacts/labels/bakeoff-*`.

```
artifacts/labels/<version>/
  manifest.json              the prompt version; written just before the first answer is saved
  replies/<judge>.jsonl      every reply, appended: question id, text, usage, raw provider response,
                             model, prompt version, attempt (1 or 2)
  labels.jsonl               the combined labels
```

- The loop: for each open question, ask every judge that still needs it, at the same time; keep the
  replies in memory; every 25 questions append them to `replies/<judge>.jsonl` (one write and one
  fsync per judge) and print where it stands.
- On any stop (an error or Ctrl-C) the calls in flight finish, everything received is saved, then
  the reason is printed. Only a power cut or a killed process loses the replies since the last save
  (at most 24 questions); a rerun asks those again.
- A question's state is derived from the reply files every time: a usable answer is final, an
  unreadable first one gets one more try, a second unreadable one is final as failed. A rerun asks
  only what is open, starting from the next attempt.
- Spend is computed from the usage the providers report, reply by reply, each counted once.
- A provider that does not answer (network down, rate limit, overload) is tried again every 5
  minutes, 12 times in a row, before the run stops with exit 4.
- A stop always says why and what to do. Everything already done is kept; rerun the same command.

| Exit | Why | Do this |
|---|---|---|
| 4 | A provider did not answer for about an hour (network down, rate limit, overload) | Check the connection, rerun |
| 6 | Out of credits at a provider | Top up, rerun |
| 8 | No judge prompt locked in `project.json`, or a paid command named another version with `--prompt-version` | Run `./start_bakeoff.sh`. Paid runs use the locked version only |
| 9 | The run folder belongs to another prompt version | Use that version's folder, or the locked one |
| 10 | Bake-off only: no report yet (`winner`, `lock`) | Let `./start_bakeoff.sh` finish |
| 11 | Bake-off only: NO-GO, no version won (or the judges were fake) | Nothing is locked; bring `docs/BAKEOFF-REPORT.md` to the agent |
| 12 | The provider refused the key (401), the account's access (403) or the model (404) | Fix the key in `.env` or the account, `./test_labeling.sh`, rerun |
| 130 | Ctrl-C. No traceback; the calls in flight finish and are saved | Rerun |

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
  set in `.env` before a rerun; questions already answered keep their answers), `text.verbosity` low, no temperature
  (unsupported), `store` false, `max_output_tokens` 1024 because the hidden reasoning counts against
  it. The visible reply is still the one or two short lines.
- Tokens are billed as used at the normal (not batch) price; spend is read back from reported usage.
