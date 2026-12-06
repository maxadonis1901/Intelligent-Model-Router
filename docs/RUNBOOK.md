# Runbook: label, train, upload

Five commands, all run by the owner, in this order. Each is safe to stop (Ctrl-C, shutdown, lost
network) and is continued by running the same command again. Keys live in `.env` only; never paste
them anywhere else.

| Step | Command | Where | Cost |
|---|---|---|---|
| 1 | `./test_labeling.sh` | this laptop | under a cent |
| 2 | `./start_labeling.sh` | this laptop | paid as used (no cap), up to a day |
| 3 | `./start_training.sh check` | the M4 Max | free, about 10 minutes |
| 4 | `./start_training.sh` | the M4 Max | free, hours (the check prints the figure) |
| 5 | `./publish_model.sh` | the M4 Max | free |

## 1. Is everything ready? (this laptop)

Needs `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env`.

```sh
./setup.sh --label          # once, if .venv does not exist yet
./test_labeling.sh          # one short prompt to each judge, one batch listed; under a cent
```

It prints one line per provider: `OK` with the model and its answer, or `FAIL` with the reason (a
wrong key, no access to the model, no credits, no network, a reply it cannot read). Fix any FAIL and
run it again. Nothing is labelled and no batch is created.

## 2. Label everything (this laptop)

```sh
./start_labeling.sh          # everything, start to finish; it asks nothing
./start_labeling.sh status   # where it stands and what it has spent, free; any time, another terminal
```

Four steps, each printed as it starts:

1. **The judge prompt** (first time only, under an hour or two). Three versions of the
   judge prompt (v3, v4, v4r) and both judges label the same 600 prompts: 150 of ours, 300 exam
   questions whose real difficulty is known (how many of 112 models got each wrong), 150 GitHub issues
   with people's time-to-fix ratings. 100 are asked twice to measure repeatability. A rule fixed
   before the run picks the winner. `docs/BAKEOFF-REPORT.md` starts with GO or NO-GO.
   - **GO:** the winner is written into `project.json` and labelling goes on with it.
   - **NO-GO:** it stops (exit 11) and spends nothing more. Bring the report to the agent.
2. **Smoke test** (once): one prompt per type and level with both judges through the normal
   API. It prints agreement and the spread of each judge's scores; a bunched spread is noted, not a
   stop, because the final scores are flattened and step 4 checks them.
3. **Every prompt** (33,414) in batches of 2,000, at most 4 per judge at a time, then a line every
   5 minutes: `Claude 6/17 done, OpenAI 5/17 done, spent $X so far (Claude $A, OpenAI $B)`. Batches finish on the providers' servers
   within 24 hours, so the laptop can be off; rerun to collect.
4. **The final labels.** `dataset/labels.jsonl` (every prompt, both judges' raw answers, the final
   complexity) and `docs/LABEL-REPORT.md`. The report's first line is **Spread: PASS** or **FAIL**:
   every band must hold 15% to 25% of the balanced prompts. On PASS it commits the labels, both
   reports and `project.json`, and pushes. A FAIL stops and is never pushed. Below the first line:
   each judge's raw scores and the final ones as bar charts, judge agreement, and five example prompts
   per band to read. Rows where the judges gave different types teach complexity only.

If it stops, it says why in a `STOPPED:` line. Do what it says, then run `./start_labeling.sh` again:
it continues where it stopped and never pays for a prompt twice.

| Exit | Why | Do this |
|---|---|---|
| 4 | A provider did not answer for about an hour (retried every 5 minutes first) | Check the internet, rerun |
| 5 | After a crash, more than one batch at the provider could be ours | Bring the message to the agent |
| 6 | Out of credits at the provider it names | Top up that account, rerun |
| 7 | Two batches in a row rejected (usually a queue limit) | Wait an hour, rerun |
| 11 | NO-GO: no judge prompt is good enough | Bring `docs/BAKEOFF-REPORT.md` to the agent |
| 12 | The provider refused the key, the account's access or the model | Fix `.env` or the account, `./test_labeling.sh`, rerun |
| 130 | You pressed Ctrl-C | Rerun when ready: batches already sent kept running and are collected |
| 1 | Anything else, or a spread FAIL | Read the message above it; bring it to the agent |

### Money

There is no spend cap (owner, 2026-12-05): every prompt is sent, batch by batch, and nothing is
estimated first. The progress line says what each judge has cost so far, read from the usage the
providers report. An empty account stops the run cleanly (exit 6): top up and rerun. Old
`*_BUDGET_USD` lines in `.env` are ignored and can be deleted.

- If OpenAI costs more than expected: `OPENAI_REASONING_EFFORT=minimal` in `.env`, move the old smoke
  test aside (`mkdir -p artifacts/labels/old-smoke-1 && mv artifacts/labels/<version>/smoke
  artifacts/labels/old-smoke-1/`; never delete it, it is a record of what was paid) and rerun.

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
