# Gold set: instructions for human annotators

The gold set is 420 prompts (30 per type, spread over five difficulty levels) that no model trains
on. Two people label each prompt on their own, without looking at each other's answers or at the
model judges' labels. Your labels measure how well the judges, and the trained router, agree with
people.

## What you get

`gold/human-labels.csv`, one row per prompt, with these columns:

| Column | Fill in |
|---|---|
| `id`, `text` | Already filled. Do not edit. |
| `annotator_1_type`, `annotator_1_complexity` | First annotator |
| `annotator_2_type`, `annotator_2_complexity` | Second annotator |
| `notes` | Optional: anything unclear about the prompt |

Rebuild it with the dataset build command if it is missing (it holds prompt text, so it is not in git;
`gold/gold-ids.csv` lists the same prompts by id and source).

## Label 1: type

Write exactly one of these names, the category that best fits the main thing being asked:

| Type | Meaning |
|---|---|
| `frontend_ui` | UI components, styling, layout, accessibility, design polish |
| `backend_logic` | APIs, services, business logic, algorithms in application code |
| `debugging` | Finding and fixing a fault, failing tests, error messages |
| `devops_shell` | Shell, CI, containers, infrastructure, deployment |
| `data_sql` | SQL, data analysis, pipelines, spreadsheets |
| `architecture_planning` | System design, technical plans, trade-offs, refactor strategy |
| `code_explain_review` | Explaining, reviewing or documenting existing code |
| `math_quant` | Mathematics, statistics, quantitative problems |
| `reasoning` | Logic puzzles and multi-step reasoning outside math |
| `knowledge_qa` | Factual and domain questions: science, medicine, law, finance, humanities |
| `writing_editing` | Drafting, rewriting, summarising, translating |
| `creative` | Fiction, poetry, brainstorming |
| `agent_tool_use` | Tool or API calls, multi-step agent actions, automation |
| `conversation` | Chat, advice, small talk |
| `other` | Anything that fits none of the above |

## Label 2: complexity

A whole number from 0 to 100: how capable an AI model must be to handle the request well.
Consider depth of reasoning, number of steps, specialist knowledge needed, ambiguity, and how costly
a subtle mistake would be. Do not rate by length alone or by how sensitive the topic is.

| Range | Band | Examples |
|---|---|---|
| 0-20 | Trivial | Greetings, one fact, simple rewording, one-step arithmetic |
| 21-40 | Simple | Short explanations, routine edits, a basic function, common knowledge with a little reasoning |
| 41-60 | Moderate | Several steps with standard methods, a typical feature or script, summarising or analysing a long text, solid domain knowledge |
| 61-80 | Hard | Non-obvious debugging, changes across several files, proofs, expert-level analysis, long writing under tight constraints |
| 81-100 | Expert | Novel algorithms or architecture, research-level problems, large ambiguous engineering work, deep synthesis across fields |

## Rules

- The prompt is something a person sent to an AI. Label the request, do not answer it.
- If the request depends on context you cannot see ("fix it", "continue"), label what is typical
  for such a request.
- Pick the band first, then the number inside it.
- Do not look anything up to decide the label. If you are unsure, write your best guess and say why
  in `notes`.
- Work in sittings of at most an hour; it is fine to stop and resume.
