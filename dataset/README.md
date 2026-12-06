# The prompts

Written by `python -m imr_training.dataset.build` from the seed in `project.json`; do not edit by hand.

- `questions.jsonl`: 33000 prompts (train 29700, validation 1650, test 1650), one JSON object per line.
- `gold.jsonl`: 414 held-out prompts for human labelling. No model trains on them.
- `labels.jsonl` (after labelling): both judges' raw answers and the final flattened complexity (`docs/LABEL-REPORT.md`).

Every prompt was written by a person, except 516 (1.6%) marked `synthetic: true`, which public datasets
generated with a language model. No prompt was written for this project.
`followup: true` marks the real short follow-up messages taken from later turns of chats.
`pool` says which part of the dataset a row belongs to: `grid` (the types below, every level),
`followup`, `short_ask` (one-line asks to an assistant) or `coding_agent` (prompts typed in
coding-agent sessions). Outside the grid, `type_hint` and `level_hint` are placeholders.

Fields: `id`, `text`, `type_hint`, `level_hint`, `source`, `source_id`, `source_url`, `licence`, `attribution`, `synthetic`, `followup`, `pool`, `split`.
`type_hint` and `level_hint` come from the source and only steer sampling; the labels
come from two LLM judges.

## Licences and attribution

Each row carries its source's licence and an `attribution` line. Stack Exchange rows are
CC BY-SA (version per post) and name the author and the question URL; any copy must keep
that and share alike. Full source list with licences: `data/SOURCES.md`.

| Licence | Prompts |
|---|---:|
| CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 13172 |
| MIT | 6156 |
| CC-BY-4.0 | 2640 |
| CC-BY-SA-4.0 | 2414 |
| ODC-BY-1.0 | 2294 |
| Apache-2.0 | 1571 |
| CC-BY-3.0 | 1156 |
| CC-BY-SA-3.0 | 902 |
| Per repository (permissive) | 827 |
| ODC-BY | 731 |
| MIT (dataset); each file keeps its repository's permissive licence | 720 |
| CC0-1.0 | 564 |
| MIT (dataset card) | 267 |

## Prompts per type

| Type | L1 | L2 | L3 | L4 | L5 | Total |
|---|---:|---:|---:|---:|---:|---:|
| frontend_ui | 256 | 256 | 256 | 512 | 0 | 1280 |
| backend_logic | 256 | 256 | 256 | 256 | 256 | 1280 |
| debugging | 11 | 501 | 256 | 256 | 256 | 1280 |
| testing | 81 | 431 | 256 | 454 | 58 | 1280 |
| devops_shell | 256 | 256 | 256 | 512 | 0 | 1280 |
| data_sql | 256 | 256 | 256 | 316 | 196 | 1280 |
| ml_data_science | 0 | 512 | 256 | 309 | 203 | 1280 |
| security | 107 | 405 | 256 | 256 | 256 | 1280 |
| architecture_planning | 0 | 512 | 256 | 256 | 256 | 1280 |
| code_explain_review | 256 | 256 | 256 | 416 | 96 | 1280 |
| math_quant | 256 | 256 | 256 | 256 | 256 | 1280 |
| reasoning | 256 | 256 | 256 | 512 | 0 | 1280 |
| science_engineering | 256 | 256 | 256 | 256 | 256 | 1280 |
| medical_health | 256 | 256 | 256 | 301 | 211 | 1280 |
| law_finance | 256 | 256 | 256 | 256 | 256 | 1280 |
| general_knowledge | 256 | 256 | 256 | 469 | 43 | 1280 |
| writing_editing | 256 | 256 | 256 | 512 | 0 | 1280 |
| summarization | 108 | 404 | 256 | 512 | 0 | 1280 |
| translation | 256 | 256 | 406 | 362 | 0 | 1280 |
| extraction_classification | 256 | 256 | 256 | 313 | 199 | 1280 |
| creative | 256 | 256 | 256 | 256 | 256 | 1280 |
| agent_tool_use | 256 | 256 | 256 | 512 | 0 | 1280 |
| conversation | 256 | 256 | 768 | 0 | 0 | 1280 |
| follow-ups | | | | | | 560 |
| short asks | | | | | | 1000 |
| coding-agent prompts | | | | | | 2000 |

## Prompts per source

| Source | Prompts | Licence |
|---|---:|---|
| agent-sessions | 2000 | MIT |
| se-stackoverflow | 2000 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| wildchat | 1997 | ODC-BY-1.0 |
| se-softwareengineering | 1291 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| ntrex | 1027 | CC-BY-SA-4.0 |
| clinc150-asks | 1000 | CC-BY-3.0 |
| swebench | 976 | MIT |
| dolly | 845 | CC-BY-SA-3.0 |
| codesearchnet | 816 | Per repository (permissive) |
| mind2web | 764 | CC-BY-4.0 |
| supergpqa | 726 | ODC-BY |
| mmlu | 722 | MIT |
| commitpackft | 709 | MIT (dataset); each file keeps its repository's permissive licence |
| se-worldbuilding | 529 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-writers | 477 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-codereview | 464 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| mmlu-pro | 459 | MIT |
| se-interpersonal | 439 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-workplace | 438 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-serverfault | 407 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-quant | 388 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-money | 363 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-ai | 363 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-unix | 357 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| billsum-extract | 344 | CC0-1.0 |
| se-sqa | 341 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| few-nerd | 339 | CC-BY-SA-4.0 |
| se-ux | 332 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-crypto | 326 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-dba | 324 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-devops | 312 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-askubuntu | 308 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-health | 307 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-stats | 303 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| gov-report | 299 | CC-BY-4.0 |
| coedit | 299 | Apache-2.0 |
| codeforces | 295 | CC-BY-4.0 |
| arc | 281 | CC-BY-SA-4.0 |
| oasst2-followups | 280 | Apache-2.0 |
| wildchat-followups | 280 | ODC-BY-1.0 |
| spider | 280 | CC-BY-SA-4.0 |
| writingprompts | 262 | MIT (dataset card) |
| medquad | 256 | CC-BY-4.0 |
| commonsense-qa | 256 | MIT |
| swebench-verified | 255 | MIT |
| spider2-lite | 249 | MIT |
| se-bioinformatics | 244 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-datascience | 224 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-math | 215 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| billsum | 214 | CC0-1.0 |
| ds1000 | 198 | CC-BY-SA-4.0 |
| se-philosophy | 196 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-puzzling | 195 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| musique | 194 | CC-BY-4.0 |
| mbpp | 191 | CC-BY-4.0 |
| se-cstheory | 180 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| sql-create-context | 179 | CC-BY-4.0 |
| apps | 166 | MIT |
| hermes-fc | 165 | Apache-2.0 |
| bird | 155 | CC-BY-SA-4.0 |
| clinc150 | 154 | CC-BY-3.0 |
| oasst2 | 143 | Apache-2.0 |
| se-economics | 143 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-law | 143 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-politics | 134 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-skeptics | 134 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-history | 134 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| nl2sh-alfa | 133 | MIT |
| omni-math | 131 | Apache-2.0 |
| musr | 131 | CC-BY-4.0 |
| numinamath | 130 | Apache-2.0 |
| humanevalpack | 126 | MIT |
| gsm8k | 122 | MIT |
| se-reverseengineering | 119 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| bigcodebench | 115 | Apache-2.0 |
| pubmedqa | 102 | MIT |
| ar-lsat | 102 | MIT |
| medmcqa | 101 | Apache-2.0 |
| se-cooking | 100 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-travel | 99 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| nl2bash | 95 | MIT |
| deepmath | 94 | MIT |
| toolbench | 92 | Apache-2.0 |
| when2call | 86 | CC-BY-4.0 |
| xlam | 86 | CC-BY-4.0 |
| glaive | 85 | Apache-2.0 |
| se-chemistry | 84 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-electronics | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-engineering | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-biology | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-earthscience | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-astronomy | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| se-physics | 83 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| banking77 | 79 | CC-BY-4.0 |
| se-mathoverflow | 68 | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) |
| strategyqa | 64 | MIT |
| humaneval | 51 | MIT |
| aime | 51 | MIT |
| medqa | 50 | CC-BY-4.0 |
| natural-questions | 43 | CC-BY-SA-3.0 |
| barexam-qa | 37 | CC-BY-SA-4.0 |
| hotpotqa | 29 | CC-BY-SA-4.0 |
| folio | 29 | CC-BY-SA-4.0 |
| lsat-lr | 28 | MIT |
| u-math | 26 | MIT |
| theoremqa | 26 | MIT |
| toolace | 2 | Apache-2.0 |

sha256 of questions.jsonl: `c31fd33fabce799578beed3b4817790eacc7022ffb855591159595421ac3b363`
