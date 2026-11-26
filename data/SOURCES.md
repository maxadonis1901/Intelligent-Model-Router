# Data sources

Generated from the registry in `training/imr_training/dataset/sources.py`
(`python -m imr_training.dataset.build` rewrites it). Licences checked on 2026-11-25.

"Prompts may be republished" means the prompt text can ship in the published dataset with
attribution. "Recipe only" means the published dataset carries only the row id and the
script that rebuilds the prompt from the original source.

Stack Exchange rows also carry the question id, its URL and the author's display name and
profile URL, as CC BY-SA requires. Rows written by a language model are marked `llm_written`.

## Sources

| Source | Types | Licence | Checked | Republish | Rows used | Notes |
|---|---|---|---|---|---:|---|
| [MBPP](https://huggingface.co/datasets/google-research-datasets/mbpp) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 242 |  |
| [HumanEval](https://huggingface.co/datasets/openai/openai_humaneval) | backend_logic | MIT | 2026-11-25 | prompts may be republished | 71 |  |
| [BigCodeBench (hard subset marks L4)](https://huggingface.co/datasets/bigcode/bigcodebench) | backend_logic | Apache-2.0 | 2026-11-25 | prompts may be republished | 191 |  |
| [CodeAlpaca-20k](https://huggingface.co/datasets/sahil2801/CodeAlpaca-20k) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 243 | Instructions written by text-davinci-003 (self-instruct). Written by a language model. |
| [APPS](https://huggingface.co/datasets/codeparrot/apps) | backend_logic | MIT | 2026-11-25 | prompts may be republished | 262 |  |
| [Codeforces (open-r1)](https://huggingface.co/datasets/open-r1/codeforces) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 477 | Level from the problem rating. |
| [HumanEvalFix (HumanEvalPack)](https://huggingface.co/datasets/bigcode/humanevalpack) | debugging | MIT | 2026-11-25 | prompts may be republished | 169 |  |
| [DebugBench](https://huggingface.co/datasets/Rtian/DebugBench) | debugging | Apache-2.0 | 2026-11-25 | recipe only | 444 | Built from LeetCode problems; kept recipe only. |
| [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) | debugging | MIT | 2026-11-25 | prompts may be republished | 321 | Level from the annotated fix time. |
| [SWE-bench](https://huggingface.co/datasets/princeton-nlp/SWE-bench) | debugging, architecture_planning | MIT | 2026-11-25 | prompts may be republished | 1636 | Issue text from public GitHub repos; level from the gold patch size. |
| [NL2Bash](https://huggingface.co/datasets/jiacheng-ye/nl2bash) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 164 |  |
| [NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 212 |  |
| [CommitPackFT (CSS, SCSS, Vue, JSX, HTML, shell, Dockerfile)](https://huggingface.co/datasets/bigcode/commitpackft) | frontend_ui, devops_shell | MIT (dataset); each file keeps its repository's permissive licence | 2026-11-25 | prompts may be republished | 1055 | Real commit messages applied to the file before the commit. |
| [Spider](https://huggingface.co/datasets/xlangai/spider) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 505 |  |
| [BIRD dev](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 293 |  |
| [DS-1000](https://huggingface.co/datasets/xlangai/DS-1000) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 207 |  |
| [sql-create-context](https://huggingface.co/datasets/b-mc2/sql-create-context) | data_sql | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 298 |  |
| [Spider 2.0-lite](https://huggingface.co/datasets/xlangai/spider2-lite) | data_sql | MIT | 2026-11-25 | prompts may be republished | 260 |  |
| [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net) | code_explain_review | Per repository (permissive) | 2026-11-25 | prompts may be republished | 1326 |  |
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | math_quant | MIT | 2026-11-25 | prompts may be republished | 203 |  |
| [Omni-MATH](https://huggingface.co/datasets/KbsdJames/Omni-MATH) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 217 | Level from the dataset's 1-10 difficulty. |
| [TheoremQA](https://huggingface.co/datasets/TIGER-Lab/TheoremQA) | math_quant | MIT | 2026-11-25 | prompts may be republished | 43 |  |
| [U-MATH](https://huggingface.co/datasets/toloka/u-math) | math_quant | MIT | 2026-11-25 | prompts may be republished | 42 |  |
| [AIME 1983-2024](https://huggingface.co/datasets/di-zhang-fdu/AIME_1983_2024) | math_quant | MIT | 2026-11-25 | prompts may be republished | 84 |  |
| [NuminaMath-1.5 (human-written sources only)](https://huggingface.co/datasets/project-numina/NuminaMath-1.5) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 217 |  |
| [DeepMath-103K](https://huggingface.co/datasets/zwhe99/DeepMath-103K) | math_quant | MIT | 2026-11-25 | prompts may be republished | 157 |  |
| [MMLU](https://huggingface.co/datasets/cais/mmlu) | knowledge_qa, math_quant | MIT | 2026-11-25 | prompts may be republished | 553 |  |
| [MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) | knowledge_qa, math_quant | MIT | 2026-11-25 | prompts may be republished | 306 |  |
| [AI2 ARC](https://huggingface.co/datasets/allenai/ai2_arc) | knowledge_qa | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 159 |  |
| [MedQA (USMLE, 4 options)](https://huggingface.co/datasets/GBaker/MedQA-USMLE-4-options) | knowledge_qa | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 47 |  |
| [MedMCQA](https://huggingface.co/datasets/openlifescienceai/medmcqa) | knowledge_qa | Apache-2.0 | 2026-11-25 | prompts may be republished | 104 |  |
| [SuperGPQA](https://huggingface.co/datasets/m-a-p/SuperGPQA) | knowledge_qa, math_quant | ODC-BY | 2026-11-25 | prompts may be republished | 586 |  |
| [BarExam QA](https://huggingface.co/datasets/reglab/barexam_qa) | knowledge_qa | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 45 |  |
| [CommonsenseQA](https://huggingface.co/datasets/tau/commonsense_qa) | reasoning | MIT | 2026-11-25 | prompts may be republished | 213 |  |
| [StrategyQA](https://huggingface.co/datasets/ChilleD/StrategyQA) | reasoning | MIT | 2026-11-25 | prompts may be republished | 85 |  |
| [HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 61 |  |
| [MuSiQue](https://huggingface.co/datasets/dgslibisey/MuSiQue) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 317 |  |
| [FOLIO](https://huggingface.co/datasets/tasksource/folio) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 61 |  |
| [AR-LSAT](https://huggingface.co/datasets/olegbask/AR-LSAT) | reasoning | MIT | 2026-11-25 | prompts may be republished | 171 |  |
| [AGIEval LSAT-LR](https://huggingface.co/datasets/hails/agieval-lsat-lr) | reasoning | MIT | 2026-11-25 | prompts may be republished | 61 |  |
| [MuSR](https://huggingface.co/datasets/TAUR-Lab/MuSR) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 231 |  |
| [CoEdIT](https://huggingface.co/datasets/grammarly/coedit) | writing_editing | Apache-2.0 | 2026-11-25 | prompts may be republished | 253 |  |
| [databricks-dolly-15k](https://huggingface.co/datasets/databricks/databricks-dolly-15k) | writing_editing, creative, knowledge_qa, reasoning | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | 891 |  |
| [GovReport](https://huggingface.co/datasets/launch/gov_report) | writing_editing | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 361 |  |
| [CNN / Daily Mail](https://huggingface.co/datasets/abisee/cnn_dailymail) | writing_editing | Apache-2.0 (articles are news copyright) | 2026-11-25 | recipe only | 132 | News articles stay recipe only. |
| [XSum](https://huggingface.co/datasets/EdinburghNLP/xsum) | writing_editing | CC-BY-SA-4.0 (articles are BBC copyright) | 2026-11-25 | recipe only | 61 | BBC articles stay recipe only. |
| [OPUS-100](https://huggingface.co/datasets/Helsinki-NLP/opus-100) | writing_editing | Mixed per corpus | 2026-11-25 | recipe only | 181 | Mixed upstream licences: recipe only. |
| [WritingPrompts](https://huggingface.co/datasets/euclaise/writingprompts) | creative | MIT (dataset card) | 2026-11-25 | prompts may be republished | 425 |  |
| [instruction-poems](https://huggingface.co/datasets/checkai/instruction-poems) | creative | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 107 |  |
| [xLAM function calling 60k (via argilla/apigen-function-calling)](https://huggingface.co/datasets/argilla/apigen-function-calling) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 333 | Queries generated by APIGen; read from the ungated Argilla copy. Written by a language model. |
| [glaive-function-calling-v2](https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 228 | Written by a language model. |
| [Hermes function calling v1](https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 952 | Written by a language model. |
| [ToolBench](https://huggingface.co/datasets/tuandunghcmut/toolbench-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 283 | Written by a language model. |
| [ToolACE](https://huggingface.co/datasets/Team-ACE/ToolACE) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 192 | Written by a language model. |
| [When2Call](https://huggingface.co/datasets/nvidia/When2Call) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 142 | Written by a language model. |
| [OpenAssistant oasst2 (first turns)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | 186 | Real user prompts: stricter cleaning. |
| [SODA](https://huggingface.co/datasets/allenai/soda) | conversation | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 170 | Written by a language model. |
| [WildChat-1M (first user turns, English, not toxic or redacted)](https://huggingface.co/datasets/allenai/WildChat-1M) | conversation, writing_editing, creative, knowledge_qa | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | 1518 | Real user prompts: stricter cleaning. |
| [Stack Exchange: serverfault.com](https://serverfault.com) | devops_shell | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 294 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: unix.stackexchange.com](https://unix.stackexchange.com) | devops_shell | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 293 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: devops.stackexchange.com](https://devops.stackexchange.com) | devops_shell | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 293 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: askubuntu.com](https://askubuntu.com) | devops_shell | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 223 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: softwareengineering.stackexchange.com](https://softwareengineering.stackexchange.com) | architecture_planning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 1361 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: codereview.stackexchange.com](https://codereview.stackexchange.com) | code_explain_review | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 804 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: math.stackexchange.com](https://math.stackexchange.com) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 358 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: mathoverflow.net](https://mathoverflow.net) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 113 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stats.stackexchange.com](https://stats.stackexchange.com) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 146 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: philosophy.stackexchange.com](https://philosophy.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 317 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: puzzling.stackexchange.com](https://puzzling.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 315 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cstheory.stackexchange.com](https://cstheory.stackexchange.com) | backend_logic | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 298 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ux.stackexchange.com](https://ux.stackexchange.com) | frontend_ui | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 439 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: dba.stackexchange.com](https://dba.stackexchange.com) | data_sql | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 293 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: physics.stackexchange.com](https://physics.stackexchange.com) | knowledge_qa | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 156 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: history.stackexchange.com](https://history.stackexchange.com) | knowledge_qa | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 158 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: law.stackexchange.com](https://law.stackexchange.com) | knowledge_qa | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 156 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: writers.stackexchange.com](https://writers.stackexchange.com) | writing_editing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 421 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: worldbuilding.stackexchange.com](https://worldbuilding.stackexchange.com) | creative | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 926 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: interpersonal.stackexchange.com](https://interpersonal.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 733 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: workplace.stackexchange.com](https://workplace.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 733 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stackoverflow.com](https://stackoverflow.com) | frontend_ui, data_sql, devops_shell, debugging, backend_logic | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 1847 | Question title and body; id, URL and author kept per row. |
| Frontend task templates (`imr-templates`) | generated | MIT (written for this project) | 2026-11-25 | prompts may be republished | 389 | Hand-written templates with slots; marked synthetic, at most 30% of frontend_ui. |
| Short agent prompts (`imr-short-agent`) | generated | MIT (written for this project) | 2026-11-25 | prompts may be republished | 600 | Hand-written short agent prompts ("run the tests", "push it") at L1. |

## Excluded sources

| Source | Why |
|---|---|
| LMSYS-Chat-1M | Its licence forbids redistribution; the brief rules it out. |
| MATH (hendrycks/competition_math) and its mirrors | Taken down after a DMCA notice. |
| GPQA | Carries a canary string asking not to train on it. |
| Humanity's Last Exam | Carries a canary string. |
| Terminal-Bench | Carries a canary string. |
| SciQ | CC BY-NC 3.0: non-commercial. |
| ScienceQA | CC BY-NC-SA 4.0: non-commercial. |
| LogiQA 2.0 | CC BY-NC-SA 4.0: non-commercial. |
| JFLEG | CC BY-NC-SA 4.0: non-commercial. |
| UGPhysics | CC BY-NC-SA 4.0: non-commercial. |
| no_robots | CC BY-NC 4.0: non-commercial. |
| DailyDialog | CC BY-NC-SA 4.0: non-commercial. |
| EmpatheticDialogues | CC BY-NC 4.0: non-commercial. |
| BIG-Bench Hard | Carries the BIG-bench canary string. |
| LiveCodeBench | Problems scraped from contest sites with unclear terms; not needed. |
| CodeXGLUE | Mixed upstream licences; CodeSearchNet is used directly instead. |
| legalbench | Per-task licences, several non-commercial. |
| FinQA | Hosted on GitHub only; MMLU-Pro and SuperGPQA cover the same cells. |
| arena-webdev-preferences | Real user prompts but 654 MB of mostly model output; WildChat covers real users. |
