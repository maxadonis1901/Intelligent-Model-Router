# Model report

**Spread: PASS.** Every band must hold 15% to 25% of the scores. The bands hold 17.9% to 22.6% of the model's scores on the 1,467 balanced test prompts, which the output map never saw.

**Real difficulty: FAIL.** The bar, set before training, is a clear win over prompt length. On 1,706 exam questions it never saw, the model orders them by how many of 112 open models get each one wrong at 0.115 (rank correlation), ahead of prompt length (0.070) and clearly ahead of random (-0.044), but the gap over length (+0.045, 95% interval -0.026 to +0.177) is too small to be sure of. As a router it still helps: sending half the questions to the cheap model by its score sends ones that 45.4% of models get wrong, against 50.6% by prompt length and 51.2% at random.

Model `artifacts/model/run-1/final`, 1,647 test prompts. Written by `python -m imr_training.eval.model_report` at 2026-12-07 09:35 UTC.

## 1. Spread

The labels (a prompt's place among the balanced training prompts):

```
trivial   0.0-0.2   19.6%  ████████
simple    0.2-0.4   21.0%  ████████
moderate  0.4-0.6   19.6%  ████████
hard      0.6-0.8   19.2%  ████████
expert    0.8-1.0   20.7%  ████████
```

The model's raw scores, before the output map:

```
trivial   0.0-0.2   17.5%  ███████
simple    0.2-0.4   20.2%  ████████
moderate  0.4-0.6   25.3%  ██████████
hard      0.6-0.8   23.0%  █████████
expert    0.8-1.0   14.0%  ██████
```

The model's complexity, after the map (what users get):

```
trivial   0.0-0.2   19.1%  ████████
simple    0.2-0.4   22.4%  █████████
moderate  0.4-0.6   22.6%  █████████
hard      0.6-0.8   17.9%  ███████
expert    0.8-1.0   18.1%  ███████
```

The map only rises, so it moves prompts along the scale without changing their order.

## 2. Order

On all 1,647 answered test prompts, including those whose judges gave different types. Rank correlation: 1 is the labels' order exactly. The two judges' agreement with each other is roughly the most a model taught by them can reach.

| scorer | rank correlation | mean error | band right |
|---|---|---|---|
| **laya** (this model) | 0.906 | 0.094 | 0.613 |
| baseline training_mean | n/a | 0.259 | 0.183 |
| baseline length_only | 0.522 | 0.213 | 0.262 |
| baseline tfidf_ridge(alpha=1.0) | 0.805 | 0.140 | 0.446 |
| judge A against judge B | 0.893 |  |  |

## 3. Type

On the 1,378 test prompts whose judges gave the same type.

| scorer | accuracy | macro F1 |
|---|---|---|
| **laya** (this model) | 90.9% | 0.871 |
| baseline majority | 9.9% | 0.008 |
| baseline tfidf_logreg(C=16.0) | 82.8% | 0.789 |

The model's mean confidence in its type is 92.4%; calibrated, it should be close to its accuracy of 90.9%.

Most common mistakes:

| judges said | model said | prompts |
|---|---|---|
| debugging | code_explain_review | 5 |
| debugging | frontend_ui | 4 |
| agent_tool_use | general_knowledge | 3 |
| debugging | backend_logic | 3 |
| general_knowledge | science_engineering | 3 |
| law_finance | general_knowledge | 3 |
| science_engineering | general_knowledge | 3 |
| ml_data_science | math_quant | 3 |

## 4. By group

The band columns are the share of the group's prompts the model puts in each band. Only the grid is balanced: short asks should sit low, coding-agent prompts and follow-ups wherever they fall. A cut prompt was longer than the model reads; it saw the start and the end.

| group | prompts | label mean | model mean | rank correlation | trivial | simple | moderate | hard | expert |
|---|---|---|---|---|---|---|---|---|---|
| coding_agent | 100 | 0.49 | 0.43 | 0.908 | 34% | 16% | 16% | 20% | 14% |
| followup | 30 | 0.23 | 0.17 | 0.702 | 67% | 23% | 10% | 0% | 0% |
| grid | 1,467 | 0.50 | 0.49 | 0.900 | 19% | 22% | 23% | 18% | 18% |
| short_ask | 50 | 0.08 | 0.06 | 0.610 | 98% | 2% | 0% | 0% | 0% |
| cut | 285 | 0.64 | 0.63 | 0.842 | 2% | 20% | 24% | 24% | 30% |
| not cut | 1,362 | 0.45 | 0.43 | 0.911 | 28% | 22% | 21% | 16% | 14% |

## 5. Real difficulty

1,706 exam questions from EmbedLLM's test set, none of them in our dataset. A question's difficulty is the share of 112 open models that got it wrong. Each column is the rank correlation with that difficulty inside one benchmark; the middle value across benchmarks counts, so one easy benchmark cannot carry a scorer.

| benchmark | questions | laya | prompt length | random |
|---|---|---|---|---|
| gpqa | 90 | -0.123 | -0.159 | -0.092 |
| gsm8k | 109 | 0.367 | 0.267 | -0.204 |
| logiqa | 51 | -0.024 | -0.177 | 0.104 |
| medmcqa | 347 | 0.115 | 0.070 | -0.044 |
| mmlu | 1,109 | 0.237 | 0.089 | -0.035 |
| **middle value** | 1,706 | 0.115 | 0.070 | -0.044 |

Clearly better than prompt length: NO (gap +0.045, 95% interval -0.026 to +0.177).

Clearly better than random: YES (gap +0.159, 95% interval +0.046 to +0.321).

Routing: send every question under a threshold to the cheap model. How hard are the questions sent there, as the share of models that get them wrong? Lower is better. All benchmarks together, as a router sees them.

| sent to the cheap model | laya threshold | laya | by prompt length | random |
|---|---|---|---|---|
| 20% | 0.11 | 43.1% | 52.6% | 51.2% |
| 40% | 0.16 | 44.8% | 50.8% | 51.2% |
| 50% | 0.20 | 45.4% | 50.6% | 51.2% |
| 60% | 0.24 | 46.8% | 49.7% | 51.2% |
| 80% | 0.36 | 49.3% | 50.9% | 51.2% |

## 6. Twenty prompts to read

Written from easiest to hardest by a person, before the model was trained. The model's order agrees with that at rank correlation 0.99; read the rows, not only the number.

| # | complexity | band | type | prompt |
|---|---|---|---|---|
| 1 | 0.00 | trivial | conversation | hi |
| 2 | 0.00 | trivial | conversation | thanks, that worked! |
| 3 | 0.01 | trivial | agent_tool_use | what are my upcoming tasks |
| 4 | 0.01 | trivial | agent_tool_use | set a timer for 10 minutes |
| 5 | 0.02 | trivial | general_knowledge | What is the capital of Australia? |
| 6 | 0.04 | trivial | translation | translate 'good morning, see you soon' into Spanish |
| 7 | 0.07 | trivial | debugging | fix the typo in the README: it says 'recieve' |
| 8 | 0.12 | trivial | creative | Write a haiku about autumn rain. |
| 9 | 0.09 | trivial | summarization | Summarize in one sentence: the meeting moved to Thursday because two people were out sick; the budget review … |
| 10 | 0.13 | trivial | backend_logic | Write a Python function that removes duplicates from a list and keeps the order. |
| 11 | 0.12 | trivial | general_knowledge | Explain the difference between a process and a thread. |
| 12 | 0.53 | moderate | debugging | Why does my React component re-render every time the parent's state changes, and how do I stop it? |
| 13 | 0.58 | moderate | data_sql | Write a SQL query for the top 3 customers by revenue in each region, ties broken by signup date. |
| 14 | 0.41 | moderate | debugging | Fix the failing test in utils/date.py: it expects UTC but gets local time. |
| 15 | 0.89 | expert | architecture_planning | Refactor this 600-line Express server into modules with dependency injection, keep every route's behaviour th… |
| 16 | 0.95 | expert | debugging | Find and fix the data race in this lock-free queue; it only shows up under heavy load on ARM. |
| 17 | 0.73 | hard | math_quant | Prove that there are infinitely many primes of the form 4k+3. |
| 18 | 0.98 | expert | architecture_planning | Design a sharded, multi-region rate limiter that stays correct under clock skew and network partitions, and e… |
| 19 | 0.98 | expert | ml_data_science | Derive the evidence lower bound for a hierarchical VAE with a learned prior, and say when the bound is tight. |
| 20 | 0.98 | expert | math_quant | Prove or refute: every bounded linear operator on a separable Hilbert space has a non-trivial closed invarian… |
