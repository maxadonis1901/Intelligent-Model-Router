# Prompt types

Besides how hard a prompt is, the model says what kind of prompt it is: one of the 24 types below.
On its own a type changes nothing; prompts follow the tiers whatever their type. A type matters when
you, or your profile, set something for it:

```sh
imr types                                     # each type and what is set for it
imr types set security --min opus             # never below Opus
imr types set conversation haiku              # always Haiku
imr types set writing_editing --max sonnet    # never above Sonnet
imr tiers set --type debugging 'sonnet 50%, opus 50%'
```

The profiles set a few: Best quality keeps `security` and `architecture_planning` at Opus or above,
and Balanced keeps `security` at Sonnet or above. `imr types` shows what is in use. See
[Settings](CONFIG.md#types) for how a type's setting combines with rules and the tiers.

## How sure it is

A type's setting is used only when the model is at least `type_min_confidence` sure of the type (0.6
by default). Otherwise the prompt follows the tiers as if no type were set, so a doubtful guess never
overrides a clear complexity score.

On 1,378 test prompts it never saw, the model gives the type both labelling judges gave 90.9% of the
time; at 0.6 or more (94% of prompts) it is right 93.1% of the time. Its mistakes are mostly between
neighbours, such as `debugging` read as `code_explain_review` or `backend_logic`, which rarely
changes the model a prompt goes to. The full figures are in the
[model report](MODEL-REPORT.md#3-type).

`imr route "…"` and `imr why` show the type and how sure the model was:

```
haiku  (claude-haiku-5-5, effort medium)
  agent tool use 97% sure · trivial 0.01
  why agent tool use, 0.01 trivial: up to your 0.20 line, so haiku
```

## The 24 types

<!-- generated: types -->

| # | Type | What it covers |
|---|---|---|
| 1 | `frontend_ui` | UI components, styling, layout, accessibility, front-end frameworks |
| 2 | `backend_logic` | APIs, services, business logic, algorithms in application code |
| 3 | `debugging` | Finding and fixing a fault: errors, crashes, wrong output, failing tests |
| 4 | `testing` | Writing or designing tests, test strategy, mocking, test tooling |
| 5 | `devops_shell` | Shell, CI, containers, cloud infrastructure, deployment, sysadmin |
| 6 | `data_sql` | SQL, databases, data pipelines, spreadsheets, data wrangling |
| 7 | `ml_data_science` | Machine learning, model training and evaluation, data science, prompting models |
| 8 | `security` | Vulnerabilities, authentication, cryptography, hardening, threat analysis |
| 9 | `architecture_planning` | System design, technical plans, trade-offs, refactor strategy |
| 10 | `code_explain_review` | Explaining, reviewing or documenting existing code |
| 11 | `math_quant` | Mathematics, statistics, calculations, quantitative problems |
| 12 | `reasoning` | Logic puzzles and multi-step reasoning outside math |
| 13 | `science_engineering` | Physics, chemistry, biology, earth science, engineering questions |
| 14 | `medical_health` | Medicine, health, symptoms, treatments, clinical questions |
| 15 | `law_finance` | Law, regulation, contracts, personal finance, economics, accounting |
| 16 | `general_knowledge` | Factual questions on history, geography, culture, everyday topics |
| 17 | `writing_editing` | Drafting, rewriting, proofreading, emails, essays, documents |
| 18 | `summarization` | Condensing a given text, meeting or document into a summary |
| 19 | `translation` | Translating text between languages |
| 20 | `extraction_classification` | Pulling fields or entities out of text, tagging, classifying, sentiment |
| 21 | `creative` | Fiction, poetry, worldbuilding, brainstorming ideas |
| 22 | `agent_tool_use` | Tool or API calls, multi-step agent actions, automation commands |
| 23 | `conversation` | Chat, advice, small talk, short follow-up messages |
| 24 | `other` | Only when no type above fits even loosely |

<!-- end generated: types -->

The names are fixed: settings files, the log and `imr route --json` use them as written here.
