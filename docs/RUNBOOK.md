# Runbook: choose the judge prompt, label, train, upload

Five commands, all run by the owner, in this order. Each is safe to stop (Ctrl-C, shutdown, lost
network) and is continued by running the same command again. Keys live in `.env` only; never paste
them anywhere else.

| Step | Command | Where | Cost |
|---|---|---|---|
| 1 | `./start_bakeoff.sh` | this laptop | $5 to $20 |
| 2 | `./start_labeling.sh`, then `./finish_labeling.sh` | this laptop | about $65 to $105 |
| 3 | `./start_training.sh check` | the M4 Max | free, about 10 minutes |
| 4 | `./start_training.sh` | the M4 Max | free, hours (the check prints the figure) |
| 5 | `./publish_model.sh` | the M4 Max | free |

## Spend caps

All in `.env`. One cap counts every paid call, bake-off and labelling together, across every run
folder. Nothing is sent if the estimate would pass a cap; the message names the cap.

- `LABEL_BUDGET_USD` (default 80): everything together. The bake-off plus the full run is expected to
  come to $70 to $125, so this will likely need raising before step 2. Raise it only after reading
  the estimate `./start_labeling.sh` prints.
- `BAKEOFF_BUDGET_USD` (default 25): the bake-off, inside the cap above.
- `OPENAI_BUDGET_USD` (default 50): what the OpenAI account holds.
- `ANTHROPIC_BUDGET_USD` (no default): the same for Anthropic, if you want it.

## 1. Choose the judge prompt (this laptop)

Needs `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env`.

```sh
./setup.sh --label          # once, if .venv does not exist yet
./start_bakeoff.sh          # sample, estimate, ask, run, report, then offer to lock the winner
./start_bakeoff.sh status   # where each run stands, free
./start_bakeoff.sh report   # the report again from finished runs, free
```

Three versions of the judge prompt (v3, v4, v4r) and both judges label the same 600 prompts: 150
of ours, 300 exam questions whose real difficulty is known (how many of 112 models got each wrong),
150 GitHub issues with people's time-to-fix ratings. 100 are asked twice to measure repeatability.
A rule fixed before the run picks the winner. `docs/BAKEOFF-REPORT.md` starts with GO or NO-GO.

- **GO:** it offers to write the winner into `project.json` and push. Labelling uses that version.
- **NO-GO:** nothing is locked and `./start_labeling.sh` will not run. Bring the report to the agent.

## 2. Label (this laptop)

```sh
./start_labeling.sh         # smoke test (115 prompts, about $1), estimate, ask, then the batches
./start_labeling.sh status  # progress at any time, free
```

1. The smoke test labels one prompt per type and level with both judges, prints agreement and the
   spread of each judge's scores, and warns if one band holds over 45%.
2. It prints the full-run estimate for 33,414 prompts from real token counts and asks before spending.
3. Batches of 2,000 go out, at most 4 per judge at a time; a line per round shows
   `Claude 6/17 done, OpenAI 5/17 done, spent $X of $Y`. Batches finish on the providers' servers
   within 24 hours, so the laptop can be off; rerun to collect.

If it stops, the message says why. The exit codes are in `docs/LABELLING.md`; the usual ones:

| Message | Do this |
|---|---|
| `Out of credits at <provider>` (exit 6) | Top up that account, rerun. Nothing is paid twice. |
| `rejected two batches in a row` (exit 7) | Wait (usually a queue limit), rerun. |
| `Stopped by the spend cap ... OPENAI_BUDGET_USD` (exit 3) | Top up OpenAI and raise the cap, or try `OPENAI_REASONING_EFFORT=minimal` in `.env`, move the old smoke test aside (`mkdir -p artifacts/labels/old-smoke-1 && mv artifacts/labels/<version>/smoke artifacts/labels/old-smoke-1/`; never delete it, its cost still counts) and rerun. |
| `Stopped by the spend cap ... LABEL_BUDGET_USD` (exit 3) | Raise `LABEL_BUDGET_USD` in `.env` if you mean to, rerun. |
| `no judge prompt is locked yet` | Run step 1 first. |
| Network or rate-limit error (exit 4) | Rerun later. |

When `status` shows nothing left:

```sh
./finish_labeling.sh        # flattens, writes the report, asks, pushes
./finish_labeling.sh -n     # the same without the commit and push
```

It writes `dataset/labels.jsonl` (every prompt, both judges' raw answers, the final complexity) and
`docs/LABEL-REPORT.md`. The report's first line is **Spread: PASS** or **FAIL**: every band must hold
15% to 25% of the balanced prompts. A FAIL is never pushed. Below it: each judge's raw scores and the
final ones as bar charts, judge agreement, and five example prompts per band to read. Rows where the
judges gave different types teach complexity only.

## 3. The check (the MacBook Pro M4 Max)

```sh
git clone https://github.com/sherwinvishesh/Intelligent-Model-Router.git
cd Intelligent-Model-Router
./setup.sh                  # .venv with the training tools; says whether the Apple GPU is seen
./start_training.sh check   # about 10 minutes
```

It trains 200 prompts, stops halfway, resumes in a fresh process, saves the model, loads it the way
users will, scores 100 test prompts and prints how long the real run will take. The real run refuses
to start until the check has passed on this machine with the same settings.

## 4. Train (the M4 Max)

```sh
./start_training.sh         # baselines, training data, fine-tune, test results, model report
```

- The first run downloads the pinned base model (about 0.8 GB). Keep the Mac plugged in; it is kept
  awake while training.
- With 48 GB or more memory: 8 prompt-question pairs per step x 8 steps per update, gradient
  checkpointing off; otherwise 4 x 16 with it on. Override with `IMR_MICRO_BATCH`, `IMR_GRAD_ACCUM`,
  `IMR_CHECKPOINTING=1`, `IMR_EPOCHS` (default 3; `IMR_EPOCHS=2` is quicker). Changing them needs a
  new `IMR_RUN=run-2` and its own check.
- The first 5% of updates warm up. After each epoch the validation prompts are scored and the bar
  chart of the model's scores is printed; the best epoch becomes the final model. State is saved
  every 100 updates and at each epoch end; rerun `./start_training.sh` to continue.
- After the first 20 updates it prints the speed and the expected finish time.
- At the end it fits the output map (the model's scores stretched to an even spread on the
  validation prompts), prints the test split next to the baselines, and writes
  `docs/MODEL-REPORT.md`. Its first line is **Spread: PASS** or **FAIL** on test prompts the map never
  saw; the second says whether the model orders exam questions by real difficulty better than
  prompt length does. It then offers to commit and push the report.
- Out of memory: `IMR_RUN=run-2 IMR_MICRO_BATCH=4 IMR_GRAD_ACCUM=16 IMR_CHECKPOINTING=1`, then
  `./start_training.sh check` and `./start_training.sh` with the same settings.

Try it:

```sh
.venv/bin/python -m imr_training.model.predict --model artifacts/model/run-1/final "Fix the race condition in this Go worker pool"
```

## 5. Upload to Hugging Face (the M4 Max)

1. Create a **write** token at https://huggingface.co/settings/tokens.
2. Add the line `HF_TOKEN=hf_...` to `.env` in the clone (the judge keys are not needed there).
3. Check, then upload:

```sh
./publish_model.sh --dry-run   # writes the model card, lists the files, uploads nothing
./publish_model.sh             # asks private or public, then asks once more, then uploads
```

The model goes to `<your HF name>/intelligent-model-router-engine` (`--repo` to change it,
`--run run-2` for another run). It refuses a model without its output map. The card is
`artifacts/model/run-1/final/README.md`. If the repo already exists its visibility is left as it is;
change it on the Hub.
