# Label report

**Spread: PASS.** Every band must hold 15% to 25% of the final scores. The bands hold 20.0% to 20.0% on the 26,451 grid prompts of the training split, which fix the scale and 18.7% to 20.9% on the 2,934 of validation and test, placed on it.

Written by `python -m imr_training.labelling finalize` at 2026-12-06 22:20 UTC, from judge prompt v4. Judge A: `claude-sonnet-5-5` (claude). Judge B: `gpt-6.2-sol` (openai).

## Rows

|  | rows | share |
|---|---|---|
| prompts | 33,414 | 100.0% |
| both judges answered | 33,358 | 99.8% |
| types agree: teach the type too | 27,923 | 83.6% |
| types differ: teach complexity only | 5,435 | 16.3% |
| a judge failed twice | 56 | 0.2% |
| still pending | 0 | 0.0% |

Answered rows per split: gold 414, test 1,647, train 29,651, validation 1,646

## How the scores spread

The judges' own numbers bunch up; they are used only to put the prompts in order. The final score is a prompt's place in that order (labelling/flatten.py).

Judge A (`claude-sonnet-5-5`), raw overall scores:

```
trivial   0.0-0.2   20.7%  ████████
simple    0.2-0.4   49.3%  ████████████████████
moderate  0.4-0.6   24.0%  ██████████
hard      0.6-0.8    5.2%  ██
expert    0.8-1.0    0.8%
```

Judge B (`gpt-6.2-sol`), raw overall scores:

```
trivial   0.0-0.2   10.7%  ████
simple    0.2-0.4   33.9%  ██████████████
moderate  0.4-0.6   40.4%  ████████████████
hard      0.6-0.8   13.8%  ██████
expert    0.8-1.0    1.2%
```

Final score, grid prompts of the training split:

```
trivial   0.0-0.2   20.0%  ████████
simple    0.2-0.4   20.0%  ████████
moderate  0.4-0.6   20.0%  ████████
hard      0.6-0.8   20.0%  ████████
expert    0.8-1.0   20.0%  ████████
```

Final score, grid prompts of validation and test:

```
trivial   0.0-0.2   20.0%  ████████
simple    0.2-0.4   20.0%  ████████
moderate  0.4-0.6   18.7%  ███████
hard      0.6-0.8   20.4%  ████████
expert    0.8-1.0   20.9%  ████████
```

9,170 distinct final scores among 33,358 prompts; the largest tie holds 95.

Every pool, on the same scale. Only the grid is balanced; a pool of easy asks should sit low.

| pool | prompts | trivial | simple | moderate | hard | expert |
|---|---|---|---|---|---|---|
| coding_agent | 2,000 | 25.9% | 14.3% | 11.9% | 19.7% | 28.2% |
| followup | 559 | 53.3% | 26.8% | 13.4% | 5.0% | 1.4% |
| grid | 29,799 | 20.0% | 20.0% | 19.8% | 20.0% | 20.1% |
| short_ask | 1,000 | 87.0% | 9.8% | 2.5% | 0.7% | 0.0% |

## Do the judges agree

| measure | value | reading |
|---|---|---|
| rank correlation of the two orders | 0.895 | 1 is the same order |
| Krippendorff's alpha, raw overall scores | 0.769 | 1 is the same number, 0 is chance |
| mean gap between the two places | 0.098 | 0 is the same place |
| places more than one band apart | 13.7% | a gap over 0.2 |

Where the judges place a prompt further apart, training teaches a wider target around its score. Whether a judge orders a prompt the same way when asked twice is measured by the bake-off: see docs/BAKEOFF-REPORT.md.

## Type agreement per type

By the type judge A gave. `agreed` are the rows where judge B gave the same type.

| type | judge A | judge B | agreed | agreement | share of type rows |
|---|---|---|---|---|---|
| frontend_ui | 1,012 | 936 | 826 | 81.6% | 3.0% |
| backend_logic | 1,216 | 1,243 | 914 | 75.2% | 3.3% |
| debugging | 2,643 | 3,550 | 2,564 | 97.0% | 9.2% |
| testing | 602 | 726 | 548 | 91.0% | 2.0% |
| devops_shell | 1,741 | 1,126 | 1,023 | 58.8% | 3.7% |
| data_sql | 1,399 | 1,400 | 1,264 | 90.4% | 4.5% |
| ml_data_science | 1,102 | 1,163 | 950 | 86.2% | 3.4% |
| security | 694 | 946 | 673 | 97.0% | 2.4% |
| architecture_planning | 1,340 | 1,061 | 917 | 68.4% | 3.3% |
| code_explain_review | 1,751 | 1,783 | 1,527 | 87.2% | 5.5% |
| math_quant | 1,930 | 2,171 | 1,772 | 91.8% | 6.3% |
| reasoning | 727 | 894 | 633 | 87.1% | 2.3% |
| science_engineering | 1,581 | 1,692 | 1,323 | 83.7% | 4.7% |
| medical_health | 1,393 | 1,363 | 1,295 | 93.0% | 4.6% |
| law_finance | 1,443 | 1,455 | 1,299 | 90.0% | 4.7% |
| general_knowledge | 3,163 | 1,830 | 1,722 | 54.4% | 6.2% |
| writing_editing | 1,078 | 1,197 | 1,002 | 92.9% | 3.6% |
| summarization | 943 | 1,039 | 929 | 98.5% | 3.3% |
| translation | 1,288 | 1,299 | 1,286 | 99.8% | 4.6% |
| extraction_classification | 1,137 | 1,451 | 1,072 | 94.3% | 3.8% |
| creative | 1,253 | 1,145 | 1,038 | 82.8% | 3.7% |
| agent_tool_use | 2,103 | 2,150 | 1,861 | 88.5% | 6.7% |
| conversation | 1,763 | 1,734 | 1,483 | 84.1% | 5.3% |
| other | 56 | 4 | 2 | 3.6% | 0.0% |

Share of `other`: judge A 0.2%, judge B 0.0%.

## Most common disagreements

| judge A | judge B | rows |
|---|---|---|
| devops_shell | debugging | 374 |
| general_knowledge | science_engineering | 256 |
| general_knowledge | reasoning | 210 |
| general_knowledge | extraction_classification | 209 |
| science_engineering | math_quant | 145 |
| devops_shell | security | 141 |
| frontend_ui | debugging | 140 |
| backend_logic | debugging | 118 |
| creative | writing_editing | 118 |
| general_knowledge | law_finance | 117 |
| architecture_planning | debugging | 106 |
| general_knowledge | conversation | 95 |
| math_quant | backend_logic | 82 |
| code_explain_review | backend_logic | 75 |
| data_sql | debugging | 75 |

## What the labels call easy and hard

Up to 5 prompts from each band, with their final score. Worth reading: does the order look right? A prompt that looks like it holds a secret is never shown.

```
trivial
  0.00  Hello there
  0.04  Answer the following question. What do you miss out on if you stay in and read book all day? A. learning B. e…
  0.09  Help me understand this code: ```php public function setHour($value) { if ($value < 0 || $value > 23) { throw…
  0.14  Show me the list of NFT Upcoming Sales.
  0.20  what is “经济技术指标” in English, IT'S A WORD OFTEN USED IN ARCHITECTURE OR BUILDING CONSTRUCTION
simple
  0.20  Add clients to Sapient banner project ``` <!-- Opening section --> <header class="row project-header sapient-…
  0.25  What's good practice for holding a very short, predefined set of data? When I was working on a programming pr…
  0.30  帮我解决一下Codex could not find system bubblewrap at /usr/bin/bwrap. Please install bubblewrap with your package m…
  0.35  Tag every entity in the text below with a specific category, as a list of entity: type. BBC THIRD PROGRAMME, …
  0.40  autodetected cuda architectures 12.0
moderate
  0.40  Can you update this SCSS so that: Apply super awesome styling to inline edit fields ``` //Fonts @import "font…
  0.45  How to move forward in balancing this equation? I want to get the molecular formula for this reaction: $$\ce{…
  0.50  Should I switch to a dark theme UI if the app is used at night? Should I dynamically change the theming of my…
  0.55  A 29-year-old Hispanic woman, gravida 3, para 3, comes to the office because of recurrent low back pain durin…
  0.60  what do my federal taxes look like
hard
  0.60  As a non-U.S. citizen, who can I write to in the U.S. government about a corrupt organization? I am a South A…
  0.65  How to "add" a parse error from an action in Jison? Is there a way to add a parse error from an action in Jis…
  0.70  Write a BigQuery query against the san_francisco_plus database: Which month in 2017 had the largest absolute …
  0.75  Why would five hundred and five be same as one? Grandpa was in his crazy math mood again. "using rot13 and yo…
  0.80  what cluster management software to use for linux? I have found the following cluster management software too…
expert
  0.80  auditctl - logging the CPU or identifier of pthread that invoked the system call `auditctl` is a great utilit…
  0.85  RabbitListenerTestHarness injects actual objects in listeners Scenario: Junit for a microservice which listen…
  0.90  Saving changes to database from WCF service not working I work on some hotel application. I have a listview i…
  0.95  Unusual Graph Ivan on his birthday was presented with array of non-negative integers $a_1, a_2, \ldots, a_n$.…
  1.00  Name the trolls TL;DR There are 11 trolls named and you should discover their names by asking yes-or-no quest…
```
