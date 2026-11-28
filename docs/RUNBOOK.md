# Runbook: label, train, upload

Three steps, all run by the owner. Each is safe to stop (Ctrl-C, shutdown, lost network) and is
continued by running the same command again. Keys live in `.env` only; never paste them anywhere else.

## 1. Label (this laptop)

Needs `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env`. Spend caps, all in `.env`:

- `OPENAI_BUDGET_USD` (default 50): what the OpenAI account holds. Nothing is sent if the estimate
  for the whole run would pass it.
- `ANTHROPIC_BUDGET_USD` (no default): the same for Anthropic, if you want it.
- `LABEL_BUDGET_USD` (default 80): both together.

Expected cost for 30,414 prompts per judge at batch prices: Claude about $20 to $30, OpenAI about $30
to $50 (most of it hidden reasoning, which the smoke test measures). The estimate printed before the
run uses real token counts.

```sh
./setup.sh --label          # once, if .venv does not exist yet
./start_labeling.sh         # smoke test (115 prompts, about $1), estimate, then the batches
./start_labeling.sh status  # progress at any time, free
```

What happens:

1. The smoke test labels one prompt per type and level with both judges and prints type agreement,
   rank correlation, the share of each complexity band per judge, the share of `other`, and warnings
   if one band holds over 45% of a judge's scores. To retune the judge prompt: edit
   `training/imr_training/labelling/prompt.py`, delete `artifacts/labels/smoke/`, rerun.
2. It prints the full-run estimate from real token counts and asks before spending.
3. Batches of 2,000 go out, at most 4 per judge at a time; a line per round shows
   `Claude 6/16 done, OpenAI 5/16 done, spent $X of $Y`. Batches finish on the providers' servers
   within 24 hours, so the laptop can be off; rerun to collect.

If it stops:

| Message | Do this |
|---|---|
| `Out of credits at <provider>` (exit 6) | Top up that account, rerun `./start_labeling.sh`. Nothing is paid twice. |
| `batch ... was rejected by the provider` twice (exit 7) | Wait (usually a queue limit), rerun. |
| `would pass the cap ... (OPENAI_BUDGET_USD)` | The run does not fit the OpenAI balance. Top up and raise the cap, or try `OPENAI_REASONING_EFFORT=minimal` in `.env`, delete `artifacts/labels/smoke/` and rerun. |
| `would pass the cap ... (LABEL_BUDGET_USD)` | Raise `LABEL_BUDGET_USD` in `.env`, rerun. |
| Network or rate-limit error | Rerun later. |

When `status` shows nothing left:

```sh
./finish_labeling.sh        # averages complexity, keeps agreed types, writes the report, asks, pushes
./finish_labeling.sh -n     # the same without the commit and push
```

It writes `dataset/labels.jsonl` (every prompt, both judges' raw answers) and
`docs/LABEL-REPORT.md` (complexity spread per judge and averaged, agreement per type, rows kept and
skipped). Prompts where the judges gave different types stay in the file but are skipped in training.

## 2. Train (the MacBook Pro M4 Max)

```sh
git clone https://github.com/sherwinvishesh/Intelligent-Model-Router.git
cd Intelligent-Model-Router
./setup.sh                  # .venv with the training tools; says whether the Apple GPU is seen
./start_training.sh         # baselines, training data, fine-tune, test results
```

- The first run downloads the pinned base model (about 0.8 GB).
- With 48 GB or more memory it trains 8 prompts per step x 8 steps per update, gradient
  checkpointing off; otherwise 4 x 16 with it on. Override with `IMR_MICRO_BATCH`, `IMR_GRAD_ACCUM`,
  `IMR_CHECKPOINTING=1`, `IMR_EPOCHS` (default 3). Changing them needs a new `IMR_RUN=run-2`.
- State is saved every 100 updates and at each epoch end; rerun `./start_training.sh` to continue.
- Out of memory: `IMR_RUN=run-2 IMR_MICRO_BATCH=4 IMR_GRAD_ACCUM=16 IMR_CHECKPOINTING=1 ./start_training.sh`.
- At the end it prints the test split (type accuracy and macro-F1, complexity Spearman, mean error,
  band accuracy) next to the baselines. Reports: `artifacts/model/run-1/train_report.json`,
  `artifacts/eval/model.json`, `artifacts/eval/baselines.json`.

Try it:

```sh
.venv/bin/python -m imr_training.model.predict "Fix the race condition in this Go worker pool"
```

## 3. Upload to Hugging Face (the M4 Max)

1. Create a **write** token at https://huggingface.co/settings/tokens.
2. Add the line `HF_TOKEN=hf_...` to `.env` in the clone (the judge keys are not needed there).
3. Check, then upload:

```sh
./publish_model.sh --dry-run   # writes the model card, lists the files, uploads nothing
./publish_model.sh             # asks private or public, then asks once more, then uploads
```

The model goes to `<your HF name>/intelligent-model-router-engine` (`--repo` to change it,
`--run run-2` for another run). The card is `artifacts/model/run-1/final/README.md`. If the repo
already exists its visibility is left as it is; change it on the Hub.
