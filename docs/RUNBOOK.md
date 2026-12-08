# Runbook: label, train, upload, try the proxy

Eight commands, all run by the owner, in this order (section 11, the comparison, is optional). Each is safe to stop (Ctrl-C, shutdown, lost
network) and is continued by running the same command again. Keys live in `.env` only; never paste
them anywhere else.

| Step | Command | Where | Cost |
|---|---|---|---|
| 1 | `./test_labeling.sh` | this laptop | under a cent |
| 2 | `./start_bakeoff.sh` | this laptop | paid as used, once, about an hour or two |
| 3 | `./start_labeling.sh` | this laptop | paid as used (no cap); the time left is printed as it goes |
| 4 | `./finalize_labeling.sh` | this laptop | free |
| 5 | `./start_training.sh check` | the M4 Max | free, about 10 minutes |
| 6 | `./start_training.sh` | the M4 Max | free, hours (the check prints the figure) |
| 7 | `./publish_model.sh` | the M4 Max | free |
| 8 | `./test_proxy.sh` | this laptop | nothing extra on a subscription; a few cents on an API key |

## 1. Is everything ready? (this laptop)

Needs `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` in `.env`.

```sh
./setup.sh --label          # once, if .venv does not exist yet
./test_labeling.sh          # one short question to each judge; under a cent
```

It prints one line per provider: `OK` with the model and its answer, or `FAIL` with the reason (a
wrong key, no access to the model, no credits, no network, a reply it cannot read). Fix any FAIL and
run it again. Nothing is labelled.

## 2. Choose the judge prompt: `./start_bakeoff.sh` (once)

Three versions of the judge prompt (v3, v4, v4r) and both judges label the same 600 prompts: 150 of
ours, 300 exam questions whose real difficulty is known (how many of 112 models got each wrong), 150
GitHub issues with people's time-to-fix ratings. 100 are asked twice to measure repeatability. A
rule fixed before the run picks the winner. `docs/BAKEOFF-REPORT.md` starts with GO or NO-GO.

- **GO:** the winner is written into `project.json`. Next: `./start_labeling.sh`.
- **NO-GO:** it stops (exit 11) and spends nothing more. Bring the report to the agent.

Run again after a lock, it says so and does nothing. `./start_bakeoff.sh status` shows where it
stands, free.

## 3. Label every question: `./start_labeling.sh`

```sh
./start_labeling.sh          # asks nothing; rerun it whenever it stops
./start_labeling.sh status   # where it stands and what it has spent, free; any time, another terminal
```

Every question (33,414) goes to both judges at the same time through the normal API, one question
after another. The answers are saved every 25 questions and again whenever it stops, with a line:
`[14:02:11] 1250 of 33414 questions done, spent $X so far (Claude $A, OpenAI $B), about 9.5 h left`.
An answer that cannot be read is asked once more; a second unreadable one marks that question failed
for that judge. Keep the laptop on and plugged in; it is kept awake while the script runs.

If it stops, it says why in a `STOPPED:` line. Do what it says, then run `./start_labeling.sh` again:
it reads what is saved and asks only the questions still open. Ctrl-C and every stop above save
first, so nothing is paid twice. Only a power cut or a killed process can lose the answers since the
last save (at most 24 questions), which are then asked again.

| Exit | Why | Do this |
|---|---|---|
| 4 | A provider did not answer for about an hour (tried again every 5 minutes first) | Check the internet, rerun |
| 6 | Out of credits at the provider it names | Top up that account, rerun |
| 8 | No judge prompt is locked yet | `./start_bakeoff.sh` first |
| 11 | Bake-off only: NO-GO, no judge prompt is good enough | Bring `docs/BAKEOFF-REPORT.md` to the agent |
| 12 | The provider refused the key, the account's access or the model | Fix `.env` or the account, `./test_labeling.sh`, rerun |
| 130 | You pressed Ctrl-C | Rerun when ready |
| 1 | Anything else | Read the message above it; bring it to the agent |

## 4. The final labels: `./finalize_labeling.sh`

It refuses until every question has a final answer from both judges. Then it writes
`dataset/labels.jsonl` (every question, both judges' raw answers, the final complexity) and
`docs/LABEL-REPORT.md`. The report's first line is **Spread: PASS** or **FAIL**: every band must hold
15% to 25% of the balanced prompts. On PASS it commits the labels, both reports and `project.json`,
and pushes. A FAIL stops and is never pushed. Below the first line: each judge's raw scores and the
final ones as bar charts, judge agreement, and five example prompts per band to read. Rows where the
judges gave different types teach complexity only.

### Money

There is no spend cap (owner, 2026-12-05): every question is sent and nothing is estimated first.
The progress line says what each judge has cost so far, read from the usage the providers report.
The normal API costs about twice the batch price the earlier design used (owner's choice, 2026-12-05).
An empty account stops the run cleanly (exit 6): top up and rerun. Old `*_BUDGET_USD` lines in `.env`
are ignored and can be deleted.

- If OpenAI costs more than expected: stop it, put `OPENAI_REASONING_EFFORT=minimal` in `.env` and
  rerun. Questions already answered keep their answers.

## 5. The check (the MacBook Pro M4 Max)

```sh
git clone https://github.com/sherwinvishesh/Intelligent-Model-Router.git
cd Intelligent-Model-Router
./setup.sh                  # .venv with the training tools; says whether the Apple GPU is seen
./start_training.sh check   # about 10 minutes
```

It trains 200 prompts, stops halfway, resumes in a fresh process, saves the model, loads it the way
users will, scores 100 test prompts and prints how long the real run will take. The real run refuses
to start until the check has passed on this machine with the same settings.

## 6. Train (the M4 Max)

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

## 7. Upload to Hugging Face (the M4 Max)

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

To fix only the card after the model is up (new wording, new figures), `git pull` on that laptop and run
`./publish_model.sh --card-only`: it rebuilds the card and replaces `README.md` and its banner
(`assets/banner.svg`) on the Hub, asks once, and uploads no weights and changes nothing else.
`--card-only --dry-run` writes the card to read first.

## 8. Try the proxy with Claude Code: `./test_proxy.sh` (this laptop)

Runs Claude Code through the proxy on 3 prompts (easy, medium, hard) and shows where each went and why.

```sh
.venv/bin/python -m pip install -e python   # once, if the library is not installed yet
./test_proxy.sh                             # --port 4800 if 4799 is taken
```

- It uses your normal Claude Code sign-in. On a subscription this costs nothing extra; on an API key,
  a few cents. Only `HF_TOKEN` is read from `.env` (the model is private for now); no other key is
  passed on.
- The proxy gets its own empty state folder and is stopped at the end; your routing settings are used.
- PASS means Claude Code answered all 3 and each prompt was routed. With the balanced profile expect
  easy to haiku, medium to sonnet, hard to fable (opus if fable is not on your plan; the script says
  when it fell back).

## 9. Use it every day: the `imr` command (any machine)

```sh
.venv/bin/python -m pip install -e python   # once; puts `imr` in .venv/bin
imr setup                                   # about a minute: profile, mode, model, status line, alias
imr claude                                  # Claude Code with every typed prompt routed
```

| When | Command |
|---|---|
| Change settings and see what each change does | `imr settings` (a page in your browser; `--project` for this project's) |
| Is everything right? | `imr doctor` (`--load` also times the model) |
| Where did the last prompts go? | `imr status`; in Claude Code, the status line |
| One model for a while | `imr pin opus`, then `imr unpin` |
| Routing off, then on | `imr off`, `imr on` (from the next prompt, no restart) |
| Where would this prompt go, and why? | `imr route "…"` (`--json`, `-v`) |
| Why did that prompt go there? | `imr why` (needs the log: `imr config set log.enabled true`) |
| What did routing save? | `imr report` (`--days 30`) |
| Try it without letting it decide | `imr config set mode shadow`, then `imr report` after a few sessions |
| Change how much goes where | `imr profile use save-money`, `imr tiers set 'haiku 30%, sonnet 50%, opus 20%'` |
| Never below Opus for security | `imr types set security --min opus` |
| Terraform always on Opus | `imr rules add 'terraform' --min opus` |
| A tool that speaks the OpenAI API (aider, the OpenAI SDKs, …) | `imr openai models haiku=gpt-5-mini sonnet=gpt-5 opus=gpt-5-pro` once, then `imr openai run <tool>` with the model `imr`; see `docs/OTHER-TOOLS.md` |
| Another tool than Claude Code | `imr config set command 'aider --model {model} --message {prompt}'`, `imr config set target command`, then `imr run "…"` |
| From another language | `imr serve`, then `POST http://127.0.0.1:4748/route {"prompt": "…"}` |
| Ask Claude Code itself ("spend less", "where would this go?") | `imr plugin install` in the project (`--user` for every project), then restart Claude Code; see `integrations/claude-code/README.md` |
| Take out the status line and alias | `imr uninstall-hooks` |

Exit codes: 0 fine, 1 failed, 2 wrong usage, 3 settings have problems, 4 the model, 5 the proxy.

To run the proxy by hand instead:

```sh
imr proxy run                                             # Ctrl-C stops it
ANTHROPIC_BASE_URL=http://127.0.0.1:4747 claude           # in another terminal
```

`-v` prints one line per routed prompt (the model and why, never the prompt).

## 10. Release to PyPI (the owner, once per release)

CI (`.github/workflows/ci.yml`) runs on every push to `main` that touches the library: lint, the tests
on Linux, macOS and Windows with Python 3.11 to 3.13, and a clean install of the built wheel. None of
it downloads the model or calls a paid API. To check the real model too, open **Actions > CI > Run
workflow** and tick "Also check the real model"; it needs the secret `HF_TOKEN` while the model is
private.

The first release:

1. Make the model public on Hugging Face (`sherwinvishesh/intelligent-model-router-engine`).
2. On pypi.org, under **Your projects > Publishing**, add a pending trusted publisher: project
   `intelligent-model-router`, owner `sherwinvishesh`, repository `Intelligent-Model-Router`,
   workflow `release.yml`, environment `pypi`.
3. On GitHub, **Settings > Environments**: create `pypi` (add yourself as a required reviewer if you
   want to approve each upload). **Settings > Secrets and variables > Actions > Variables**: add
   `PYPI_PUBLISH` = `true`.
4. **Settings > Code security**: turn on private vulnerability reporting (`SECURITY.md` points there).
5. Create a release with the tag `v` + the version in `python/src/intelligent_model_router/__init__.py`
   (`v0.1.0`). The release workflow checks the tag matches, builds, and uploads.

Every later release: raise `__version__` and the plugin's version in
`integrations/claude-code/.claude-plugin/plugin.json` (a test keeps them equal), push, then step 5.

## 11. Compare laya with other scorers: `./start_comparison.sh` (this laptop, optional)

How well does each scorer tell easy prompts from hard ones? laya and four free baselines (prompt
length, random, TF-IDF ridge) against jev (TypeSafe System One), gpt-6-luna (the OpenAI Decisions
API), Claude Opus 5.5 and GPT-6.2 Sol asked directly with one rubric, and the two v4 judges. The
prompts: the 1,706 EmbedLLM test questions not in our dataset (real difficulty known) and 200 of our
labelled test prompts. The judges score the exam questions only; they made the labels of ours.

Keys in `.env` (repo root, never committed), only for the providers you run: `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`, `TYPESAFE_API_KEY` (the jev key). One per line, `NAME=value`, no quotes or spaces.

```sh
./test_comparison.sh                    # is it ready? an easy and a hard prompt to every scorer; a few cents
./test_comparison.sh --skip openai      # the same, leaving a provider out
```

Each scorer prints OK (it answered and put the hard prompt higher), WARN (it answered, but not in
that order) or FAIL with the reason: a missing key, a refused key or model, no credit, the network.
Nothing is saved. Fix every FAIL and run it again until it says Ready.

```sh
./start_comparison.sh plan              # what it would ask and roughly cost; free
./start_comparison.sh --limit 5         # a trial: 5 prompts of each set per scorer, a few cents
./start_comparison.sh plan              # the estimate again, now from the trial's real costs
./start_comparison.sh                   # everything; shows the plan and asks once before spending
./start_comparison.sh --skip openai     # leave out every OpenAI scorer (also: anthropic, typesafe,
                                        # or names: jev, luna, opus, gpt, judge-claude, judge-openai)
./start_comparison.sh status            # answers saved and dollars spent; free
./start_comparison.sh report            # write docs/COMPARISON-REPORT.md again; free
```

The first estimate is about $24: Anthropic about $12, OpenAI about $12, TypeSafe about two cents.
Spend caps per provider, in dollars, in `.env`: `IMR_COMPARE_CAP_ANTHROPIC` (default 15),
`IMR_COMPARE_CAP_OPENAI` (15), `IMR_COMPARE_CAP_TYPESAFE` (2). Before each batch of 25 the batch's
cost is estimated; a batch that could pass the cap is not sent, and that provider's remaining scorers
are skipped while the others go on. Answers are saved every 25 prompts in `artifacts/compare/`; run it
again to continue, nothing is paid twice. The report is written after every run.

Stops: 4 a provider down for an hour, 6 out of credits, 7 a spend cap reached (raise it in `.env`),
12 a key missing or refused (fix it, or `--skip` that provider), 130 Ctrl-C. Each is continued by
running the same command again.

Not compared: RouteLLM, NVIDIA's prompt task and complexity classifier, Arch-Router and
semantic-router. They run locally for free and can be added later.
