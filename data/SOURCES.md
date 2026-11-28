# Data sources

Generated from the registry in `training/imr_training/dataset/sources.py`
(`python -m imr_training.dataset.build` rewrites it). Licences checked on 2026-11-25.

"Prompts may be republished" means the prompt text can ship in the published dataset with
attribution. "Recipe only" means the published dataset carries only the row id and the
script that rebuilds the prompt from the original source.

Stack Exchange rows also carry the question id, its URL and the author's display name and
profile URL, as CC BY-SA requires. Rows written by a language model upstream are marked
`synthetic`. No prompt is written for this project.

## Sources

| Source | Types | Licence | Checked | Republish | Rows used | Notes |
|---|---|---|---|---|---:|---|
| [MBPP](https://huggingface.co/datasets/google-research-datasets/mbpp) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 196 |  |
| [HumanEval](https://huggingface.co/datasets/openai/openai_humaneval) | backend_logic | MIT | 2026-11-25 | prompts may be republished | 52 |  |
| [BigCodeBench (hard subset marks L4)](https://huggingface.co/datasets/bigcode/bigcodebench) | backend_logic | Apache-2.0 | 2026-11-25 | prompts may be republished | 117 |  |
| [CodeAlpaca-20k](https://huggingface.co/datasets/sahil2801/CodeAlpaca-20k) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 0 | Instructions written by text-davinci-003 (self-instruct). Written by a language model. |
| [APPS](https://huggingface.co/datasets/codeparrot/apps) | backend_logic | MIT | 2026-11-25 | prompts may be republished | 169 |  |
| [Codeforces (open-r1)](https://huggingface.co/datasets/open-r1/codeforces) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 297 | Level from the problem rating. |
| [HumanEvalFix (HumanEvalPack)](https://huggingface.co/datasets/bigcode/humanevalpack) | debugging | MIT | 2026-11-25 | prompts may be republished | 127 |  |
| [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) | debugging | MIT | 2026-11-25 | prompts may be republished | 259 | Level from the annotated fix time. |
| [SWE-bench](https://huggingface.co/datasets/princeton-nlp/SWE-bench) | debugging, architecture_planning | MIT | 2026-11-25 | prompts may be republished | 990 | Issue text from public GitHub repos; level from the gold patch size. |
| [NL2Bash](https://huggingface.co/datasets/jiacheng-ye/nl2bash) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 96 |  |
| [NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 134 |  |
| [CommitPackFT (CSS, SCSS, Vue, JSX, HTML, shell, Dockerfile)](https://huggingface.co/datasets/bigcode/commitpackft) | frontend_ui, devops_shell | MIT (dataset); each file keeps its repository's permissive licence | 2026-11-25 | prompts may be republished | 721 | Real commit messages applied to the file before the commit. |
| [Spider](https://huggingface.co/datasets/xlangai/spider) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 284 |  |
| [BIRD dev](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 158 |  |
| [DS-1000](https://huggingface.co/datasets/xlangai/DS-1000) | data_sql, ml_data_science | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 201 |  |
| [sql-create-context](https://huggingface.co/datasets/b-mc2/sql-create-context) | data_sql | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 182 |  |
| [Spider 2.0-lite](https://huggingface.co/datasets/xlangai/spider2-lite) | data_sql | MIT | 2026-11-25 | prompts may be republished | 250 |  |
| [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net) | code_explain_review | Per repository (permissive) | 2026-11-25 | prompts may be republished | 827 |  |
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | math_quant | MIT | 2026-11-25 | prompts may be republished | 124 |  |
| [Omni-MATH](https://huggingface.co/datasets/KbsdJames/Omni-MATH) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 132 | Level from the dataset's 1-10 difficulty. |
| [TheoremQA](https://huggingface.co/datasets/TIGER-Lab/TheoremQA) | math_quant | MIT | 2026-11-25 | prompts may be republished | 26 |  |
| [U-MATH](https://huggingface.co/datasets/toloka/u-math) | math_quant | MIT | 2026-11-25 | prompts may be republished | 27 |  |
| [AIME 1983-2024](https://huggingface.co/datasets/di-zhang-fdu/AIME_1983_2024) | math_quant | MIT | 2026-11-25 | prompts may be republished | 51 |  |
| [NuminaMath-1.5 (human-written sources only)](https://huggingface.co/datasets/project-numina/NuminaMath-1.5) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 133 |  |
| [DeepMath-103K](https://huggingface.co/datasets/zwhe99/DeepMath-103K) | math_quant | MIT | 2026-11-25 | prompts may be republished | 94 |  |
| [MMLU](https://huggingface.co/datasets/cais/mmlu) | general_knowledge, math_quant, science_engineering, medical_health, law_finance, security, ml_data_science, reasoning | MIT | 2026-11-25 | prompts may be republished | 735 |  |
| [MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) | general_knowledge, math_quant, science_engineering, medical_health, law_finance | MIT | 2026-11-25 | prompts may be republished | 465 |  |
| [AI2 ARC](https://huggingface.co/datasets/allenai/ai2_arc) | science_engineering | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 285 |  |
| [MedQA (USMLE, 4 options)](https://huggingface.co/datasets/GBaker/MedQA-USMLE-4-options) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 51 |  |
| [MedMCQA](https://huggingface.co/datasets/openlifescienceai/medmcqa) | medical_health | Apache-2.0 | 2026-11-25 | prompts may be republished | 103 |  |
| [SuperGPQA](https://huggingface.co/datasets/m-a-p/SuperGPQA) | science_engineering, medical_health, law_finance, general_knowledge, math_quant | ODC-BY | 2026-11-25 | prompts may be republished | 731 |  |
| [BarExam QA](https://huggingface.co/datasets/reglab/barexam_qa) | law_finance | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 37 |  |
| [CommonsenseQA](https://huggingface.co/datasets/tau/commonsense_qa) | reasoning | MIT | 2026-11-25 | prompts may be republished | 260 |  |
| [StrategyQA](https://huggingface.co/datasets/ChilleD/StrategyQA) | reasoning | MIT | 2026-11-25 | prompts may be republished | 65 |  |
| [HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 29 |  |
| [MuSiQue](https://huggingface.co/datasets/dgslibisey/MuSiQue) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 197 |  |
| [FOLIO](https://huggingface.co/datasets/tasksource/folio) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 29 |  |
| [AR-LSAT](https://huggingface.co/datasets/olegbask/AR-LSAT) | reasoning | MIT | 2026-11-25 | prompts may be republished | 103 |  |
| [AGIEval LSAT-LR](https://huggingface.co/datasets/hails/agieval-lsat-lr) | reasoning | MIT | 2026-11-25 | prompts may be republished | 29 |  |
| [MuSR](https://huggingface.co/datasets/TAUR-Lab/MuSR) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 132 |  |
| [CoEdIT](https://huggingface.co/datasets/grammarly/coedit) | writing_editing | Apache-2.0 | 2026-11-25 | prompts may be republished | 303 |  |
| [databricks-dolly-15k](https://huggingface.co/datasets/databricks/databricks-dolly-15k) | summarization, extraction_classification, creative, general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | 841 |  |
| [GovReport](https://huggingface.co/datasets/launch/gov_report) | summarization | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 303 |  |
| [WritingPrompts](https://huggingface.co/datasets/euclaise/writingprompts) | creative | MIT (dataset card) | 2026-11-25 | prompts may be republished | 244 |  |
| [instruction-poems](https://huggingface.co/datasets/checkai/instruction-poems) | creative | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 65 |  |
| [xLAM function calling 60k (via argilla/apigen-function-calling)](https://huggingface.co/datasets/argilla/apigen-function-calling) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 0 | Queries generated by APIGen; read from the ungated Argilla copy. Written by a language model. |
| [glaive-function-calling-v2](https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 0 | Written by a language model. |
| [Hermes function calling v1](https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 1 | Written by a language model. |
| [ToolBench](https://huggingface.co/datasets/tuandunghcmut/toolbench-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 2 | Written by a language model. |
| [ToolACE](https://huggingface.co/datasets/Team-ACE/ToolACE) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 0 | Written by a language model. |
| [When2Call](https://huggingface.co/datasets/nvidia/When2Call) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 0 | Written by a language model. |
| [OpenAssistant oasst2 (first turns)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | 145 | Real user prompts: stricter cleaning. |
| [SODA](https://huggingface.co/datasets/allenai/soda) | conversation | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 0 | Written by a language model. |
| [WildChat-1M (first user turns, English, not toxic or redacted)](https://huggingface.co/datasets/allenai/WildChat-1M) | translation, summarization, extraction_classification, creative, writing_editing, conversation, general_knowledge | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | 1992 | Real user prompts: stricter cleaning. |
| [WildChat-1M (later user turns under 80 characters)](https://huggingface.co/datasets/allenai/WildChat-1M) | conversation | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | 280 | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [OpenAssistant oasst2 (later prompter turns under 80 characters)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | 280 | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [NTREX-128 (news sentences, professional translations)](https://huggingface.co/datasets/mteb/NTREX) | translation | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 1045 | Instruction line from wrap.py; the sentence is human-written. |
| [BillSum (US Congress and California bills)](https://huggingface.co/datasets/FiscalNote/billsum) | summarization | CC0-1.0 | 2026-11-25 | prompts may be republished | 217 | Instruction line from wrap.py. |
| [BillSum train split, asked for structured fields](https://huggingface.co/datasets/FiscalNote/billsum) | extraction_classification | CC0-1.0 | 2026-11-25 | prompts may be republished | 347 | Instruction line from wrap.py. |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | extraction_classification | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 79 | Instruction line from wrap.py. |
| [CLINC150 (plus)](https://huggingface.co/datasets/clinc/clinc_oos) | extraction_classification | CC-BY-3.0 | 2026-11-25 | prompts may be republished | 155 | Instruction line from wrap.py. |
| [Few-NERD (supervised)](https://huggingface.co/datasets/DFKI-SLT/few-nerd) | extraction_classification | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 347 | Instruction line from wrap.py; sentences from Wikipedia. |
| [SNIPS voice assistant commands](https://huggingface.co/datasets/benayas/snips) | agent_tool_use | Apache-2.0 (Hub card) | 2026-11-25 | prompts may be republished | 130 |  |
| [MASSIVE (English)](https://huggingface.co/datasets/mteb/amazon_massive_intent) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 260 |  |
| [Mind2Web task descriptions](https://huggingface.co/datasets/osunlp/Multimodal-Mind2Web) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 905 | Task text from Mind2Web (CC BY 4.0); read from the Multimodal-Mind2Web parquet, whose OpenRAIL terms cover its screenshots, which we do not use. |
| [PubMedQA (expert-labelled)](https://huggingface.co/datasets/qiaojin/PubMedQA) | medical_health | MIT | 2026-11-25 | prompts may be republished | 104 |  |
| [MedQuAD (NIH consumer health questions)](https://huggingface.co/datasets/lavita/MedQuAD) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 260 | Licence from the original repo (abachaa/MedQuAD). |
| [Natural Questions (Google search queries)](https://huggingface.co/datasets/sentence-transformers/natural-questions) | general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | 43 | Real user prompts: stricter cleaning. |
| [Stack Exchange: serverfault.com](https://serverfault.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 411 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: unix.stackexchange.com](https://unix.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 363 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: devops.stackexchange.com](https://devops.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 315 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: askubuntu.com](https://askubuntu.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 311 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: softwareengineering.stackexchange.com](https://softwareengineering.stackexchange.com) | architecture_planning, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 1308 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: codereview.stackexchange.com](https://codereview.stackexchange.com) | code_explain_review | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 471 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: math.stackexchange.com](https://math.stackexchange.com) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 218 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: mathoverflow.net](https://mathoverflow.net) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 69 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stats.stackexchange.com](https://stats.stackexchange.com) | math_quant, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 308 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: philosophy.stackexchange.com](https://philosophy.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 199 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: puzzling.stackexchange.com](https://puzzling.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 198 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cstheory.stackexchange.com](https://cstheory.stackexchange.com) | backend_logic | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 182 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ux.stackexchange.com](https://ux.stackexchange.com) | frontend_ui | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 334 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: dba.stackexchange.com](https://dba.stackexchange.com) | data_sql, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 331 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: physics.stackexchange.com](https://physics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 84 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: history.stackexchange.com](https://history.stackexchange.com) | general_knowledge, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 137 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: law.stackexchange.com](https://law.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 146 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: writers.stackexchange.com](https://writers.stackexchange.com) | writing_editing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 485 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: worldbuilding.stackexchange.com](https://worldbuilding.stackexchange.com) | creative | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 538 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: interpersonal.stackexchange.com](https://interpersonal.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 446 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: workplace.stackexchange.com](https://workplace.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 445 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stackoverflow.com](https://stackoverflow.com) | frontend_ui, data_sql, devops_shell, debugging, backend_logic, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 2028 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: sqa.stackexchange.com](https://sqa.stackexchange.com) | testing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 349 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: crypto.stackexchange.com](https://crypto.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 330 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: reverseengineering.stackexchange.com](https://reverseengineering.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 121 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: datascience.stackexchange.com](https://datascience.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 229 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ai.stackexchange.com](https://ai.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 365 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: chemistry.stackexchange.com](https://chemistry.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: biology.stackexchange.com](https://biology.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 84 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: engineering.stackexchange.com](https://engineering.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: electronics.stackexchange.com](https://electronics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 84 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: astronomy.stackexchange.com](https://astronomy.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: earthscience.stackexchange.com](https://earthscience.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 84 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: health.stackexchange.com](https://health.stackexchange.com) | medical_health | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 311 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: bioinformatics.stackexchange.com](https://bioinformatics.stackexchange.com) | science_engineering, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 247 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: money.stackexchange.com](https://money.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 369 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: economics.stackexchange.com](https://economics.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 145 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: quant.stackexchange.com](https://quant.stackexchange.com) | law_finance, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 396 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: skeptics.stackexchange.com](https://skeptics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 135 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: travel.stackexchange.com](https://travel.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 99 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cooking.stackexchange.com](https://cooking.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 102 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: politics.stackexchange.com](https://politics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 136 | Question title and body; id, URL and author kept per row. |

## Excluded sources

| Source | Why |
|---|---|
| DebugBench | Built from LeetCode problems. Text may not be republished, and every prompt must ship in the repository (owner, 2026-11-27). |
| CNN/DailyMail | News articles under the publishers' copyright. Text may not be republished, and every prompt must ship in the repository (owner, 2026-11-27). |
| XSum | BBC articles. Text may not be republished, and every prompt must ship in the repository (owner, 2026-11-27). |
| OPUS-100 | Mixed upstream corpus licences. Text may not be republished, and every prompt must ship in the repository (owner, 2026-11-27). |
| security.stackexchange.com, medicalsciences.stackexchange.com | Not in the 2025 mirror. |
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
