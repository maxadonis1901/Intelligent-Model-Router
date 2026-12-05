# Data sources

Generated from the registry in `training/imr_training/dataset/sources.py`
(`python -m imr_training.dataset.build` rewrites it). Licences checked on 2026-11-25 unless a row
names a later day. Every Hub dataset card was read again on 2026-12-05; none had changed.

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
| [APPS](https://huggingface.co/datasets/codeparrot/apps) | backend_logic | MIT | 2026-11-25 | prompts may be republished | 167 |  |
| [Codeforces (open-r1)](https://huggingface.co/datasets/open-r1/codeforces) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 298 | Level from the problem rating. |
| [HumanEvalFix (HumanEvalPack)](https://huggingface.co/datasets/bigcode/humanevalpack) | debugging | MIT | 2026-11-25 | prompts may be republished | 128 |  |
| [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) | debugging | MIT | 2026-11-25 | prompts may be republished | 258 | Level from the annotated fix time. |
| [SWE-bench](https://huggingface.co/datasets/princeton-nlp/SWE-bench) | debugging, architecture_planning | MIT | 2026-11-25 | prompts may be republished | 990 | Issue text from public GitHub repos; level from the gold patch size. |
| [NL2Bash](https://huggingface.co/datasets/jiacheng-ye/nl2bash) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 97 |  |
| [NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | devops_shell | MIT | 2026-11-25 | prompts may be republished | 134 |  |
| [CommitPackFT (CSS, SCSS, Vue, JSX, HTML, shell, Dockerfile)](https://huggingface.co/datasets/bigcode/commitpackft) | frontend_ui, devops_shell | MIT (dataset); each file keeps its repository's permissive licence | 2026-11-25 | prompts may be republished | 720 | Real commit messages applied to the file before the commit. |
| [Spider](https://huggingface.co/datasets/xlangai/spider) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 284 |  |
| [BIRD dev](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 158 |  |
| [DS-1000](https://huggingface.co/datasets/xlangai/DS-1000) | data_sql, ml_data_science | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 200 |  |
| [sql-create-context](https://huggingface.co/datasets/b-mc2/sql-create-context) | data_sql | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 182 |  |
| [Spider 2.0-lite](https://huggingface.co/datasets/xlangai/spider2-lite) | data_sql | MIT | 2026-11-25 | prompts may be republished | 250 |  |
| [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net) | code_explain_review | Per repository (permissive) | 2026-11-25 | prompts may be republished | 827 |  |
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | math_quant | MIT | 2026-11-25 | prompts may be republished | 125 |  |
| [Omni-MATH](https://huggingface.co/datasets/KbsdJames/Omni-MATH) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 133 | Level from the dataset's 1-10 difficulty. |
| [TheoremQA](https://huggingface.co/datasets/TIGER-Lab/TheoremQA) | math_quant | MIT | 2026-11-25 | prompts may be republished | 26 |  |
| [U-MATH](https://huggingface.co/datasets/toloka/u-math) | math_quant | MIT | 2026-11-25 | prompts may be republished | 26 |  |
| [AIME 1983-2024](https://huggingface.co/datasets/di-zhang-fdu/AIME_1983_2024) | math_quant | MIT | 2026-11-25 | prompts may be republished | 53 |  |
| [NuminaMath-1.5 (human-written sources only)](https://huggingface.co/datasets/project-numina/NuminaMath-1.5) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | 132 |  |
| [DeepMath-103K](https://huggingface.co/datasets/zwhe99/DeepMath-103K) | math_quant | MIT | 2026-11-25 | prompts may be republished | 95 |  |
| [MMLU](https://huggingface.co/datasets/cais/mmlu) | general_knowledge, math_quant, science_engineering, medical_health, law_finance, security, ml_data_science, reasoning | MIT | 2026-11-25 | prompts may be republished | 731 |  |
| [MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) | general_knowledge, math_quant, science_engineering, medical_health, law_finance | MIT | 2026-11-25 | prompts may be republished | 465 |  |
| [AI2 ARC](https://huggingface.co/datasets/allenai/ai2_arc) | science_engineering | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 285 |  |
| [MedQA (USMLE, 4 options)](https://huggingface.co/datasets/GBaker/MedQA-USMLE-4-options) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 51 |  |
| [MedMCQA](https://huggingface.co/datasets/openlifescienceai/medmcqa) | medical_health | Apache-2.0 | 2026-11-25 | prompts may be republished | 103 |  |
| [SuperGPQA](https://huggingface.co/datasets/m-a-p/SuperGPQA) | science_engineering, medical_health, law_finance, general_knowledge, math_quant | ODC-BY | 2026-11-25 | prompts may be republished | 731 |  |
| [BarExam QA](https://huggingface.co/datasets/reglab/barexam_qa) | law_finance | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 37 |  |
| [CommonsenseQA](https://huggingface.co/datasets/tau/commonsense_qa) | reasoning | MIT | 2026-11-25 | prompts may be republished | 260 |  |
| [StrategyQA](https://huggingface.co/datasets/ChilleD/StrategyQA) | reasoning | MIT | 2026-11-25 | prompts may be republished | 65 |  |
| [HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 30 |  |
| [MuSiQue](https://huggingface.co/datasets/dgslibisey/MuSiQue) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 196 |  |
| [FOLIO](https://huggingface.co/datasets/tasksource/folio) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 29 |  |
| [AR-LSAT](https://huggingface.co/datasets/olegbask/AR-LSAT) | reasoning | MIT | 2026-11-25 | prompts may be republished | 103 |  |
| [AGIEval LSAT-LR](https://huggingface.co/datasets/hails/agieval-lsat-lr) | reasoning | MIT | 2026-11-25 | prompts may be republished | 28 |  |
| [MuSR](https://huggingface.co/datasets/TAUR-Lab/MuSR) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 133 |  |
| [CoEdIT](https://huggingface.co/datasets/grammarly/coedit) | writing_editing | Apache-2.0 | 2026-11-25 | prompts may be republished | 303 |  |
| [databricks-dolly-15k](https://huggingface.co/datasets/databricks/databricks-dolly-15k) | summarization, extraction_classification, creative, general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | 859 |  |
| [GovReport](https://huggingface.co/datasets/launch/gov_report) | summarization | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 304 |  |
| [WritingPrompts](https://huggingface.co/datasets/euclaise/writingprompts) | creative | MIT (dataset card) | 2026-11-25 | prompts may be republished | 267 |  |
| [xLAM function calling 60k (via argilla/apigen-function-calling)](https://huggingface.co/datasets/argilla/apigen-function-calling) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 89 | Queries generated by APIGen; read from the ungated Argilla copy. Written by a language model. |
| [glaive-function-calling-v2](https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 88 | Written by a language model. |
| [Hermes function calling v1](https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 172 | Written by a language model. |
| [ToolBench](https://huggingface.co/datasets/tuandunghcmut/toolbench-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 94 | Written by a language model. |
| [ToolACE](https://huggingface.co/datasets/Team-ACE/ToolACE) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | 4 | Written by a language model. |
| [When2Call](https://huggingface.co/datasets/nvidia/When2Call) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 87 | Written by a language model. |
| [OpenAssistant oasst2 (first turns)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | 145 | Real user prompts: stricter cleaning. |
| [SODA](https://huggingface.co/datasets/allenai/soda) | conversation | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 0 | Written by a language model. |
| [WildChat-1M (first user turns, English, not toxic or redacted)](https://huggingface.co/datasets/allenai/WildChat-1M) | translation, summarization, extraction_classification, creative, writing_editing, conversation, general_knowledge | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | 2014 | Real user prompts: stricter cleaning. |
| [WildChat-1M (later user turns under 80 characters)](https://huggingface.co/datasets/allenai/WildChat-1M) | conversation | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | 280 | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [OpenAssistant oasst2 (later prompter turns under 80 characters)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | 280 | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [NTREX-128 (news sentences, professional translations)](https://huggingface.co/datasets/mteb/NTREX) | translation | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 1045 | Instruction line from wrap.py; the sentence is human-written. |
| [BillSum (US Congress and California bills)](https://huggingface.co/datasets/FiscalNote/billsum) | summarization | CC0-1.0 | 2026-11-25 | prompts may be republished | 217 | Instruction line from wrap.py. |
| [BillSum train split, asked for structured fields](https://huggingface.co/datasets/FiscalNote/billsum) | extraction_classification | CC0-1.0 | 2026-11-25 | prompts may be republished | 347 | Instruction line from wrap.py. |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | extraction_classification | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 80 | Instruction line from wrap.py. |
| [CLINC150 (plus)](https://huggingface.co/datasets/clinc/clinc_oos) | extraction_classification | CC-BY-3.0 | 2026-11-25 | prompts may be republished | 156 | Instruction line from wrap.py. |
| [Few-NERD (supervised)](https://huggingface.co/datasets/DFKI-SLT/few-nerd) | extraction_classification | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | 346 | Instruction line from wrap.py; sentences from Wikipedia. |
| [Mind2Web task descriptions](https://huggingface.co/datasets/osunlp/Multimodal-Mind2Web) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 764 | Task text from Mind2Web (CC BY 4.0); read from the Multimodal-Mind2Web parquet, whose OpenRAIL terms cover its screenshots, which we do not use. |
| [PubMedQA (expert-labelled)](https://huggingface.co/datasets/qiaojin/PubMedQA) | medical_health | MIT | 2026-11-25 | prompts may be republished | 103 |  |
| [MedQuAD (NIH consumer health questions)](https://huggingface.co/datasets/lavita/MedQuAD) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | 260 | Licence from the original repo (abachaa/MedQuAD). |
| [Natural Questions (Google search queries)](https://huggingface.co/datasets/sentence-transformers/natural-questions) | general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | 43 | Real user prompts: stricter cleaning. |
| [Stack Exchange: serverfault.com](https://serverfault.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 412 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: unix.stackexchange.com](https://unix.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 364 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: devops.stackexchange.com](https://devops.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 315 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: askubuntu.com](https://askubuntu.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 314 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: softwareengineering.stackexchange.com](https://softwareengineering.stackexchange.com) | architecture_planning, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 1308 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: codereview.stackexchange.com](https://codereview.stackexchange.com) | code_explain_review | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 471 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: math.stackexchange.com](https://math.stackexchange.com) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 218 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: mathoverflow.net](https://mathoverflow.net) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 68 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stats.stackexchange.com](https://stats.stackexchange.com) | math_quant, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 309 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: philosophy.stackexchange.com](https://philosophy.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 200 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: puzzling.stackexchange.com](https://puzzling.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 198 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cstheory.stackexchange.com](https://cstheory.stackexchange.com) | backend_logic | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 183 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ux.stackexchange.com](https://ux.stackexchange.com) | frontend_ui | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 334 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: dba.stackexchange.com](https://dba.stackexchange.com) | data_sql, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 329 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: physics.stackexchange.com](https://physics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: history.stackexchange.com](https://history.stackexchange.com) | general_knowledge, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 136 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: law.stackexchange.com](https://law.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 146 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: writers.stackexchange.com](https://writers.stackexchange.com) | writing_editing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 486 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: worldbuilding.stackexchange.com](https://worldbuilding.stackexchange.com) | creative | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 536 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: interpersonal.stackexchange.com](https://interpersonal.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 446 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: workplace.stackexchange.com](https://workplace.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 445 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stackoverflow.com](https://stackoverflow.com) | frontend_ui, data_sql, devops_shell, debugging, backend_logic, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 2027 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: sqa.stackexchange.com](https://sqa.stackexchange.com) | testing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 349 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: crypto.stackexchange.com](https://crypto.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 329 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: reverseengineering.stackexchange.com](https://reverseengineering.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 121 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: datascience.stackexchange.com](https://datascience.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 229 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ai.stackexchange.com](https://ai.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 365 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: chemistry.stackexchange.com](https://chemistry.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 86 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: biology.stackexchange.com](https://biology.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: engineering.stackexchange.com](https://engineering.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 83 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: electronics.stackexchange.com](https://electronics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: astronomy.stackexchange.com](https://astronomy.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 83 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: earthscience.stackexchange.com](https://earthscience.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 85 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: health.stackexchange.com](https://health.stackexchange.com) | medical_health | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 312 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: bioinformatics.stackexchange.com](https://bioinformatics.stackexchange.com) | science_engineering, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 247 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: money.stackexchange.com](https://money.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 369 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: economics.stackexchange.com](https://economics.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 145 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: quant.stackexchange.com](https://quant.stackexchange.com) | law_finance, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 394 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: skeptics.stackexchange.com](https://skeptics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 136 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: travel.stackexchange.com](https://travel.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 101 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cooking.stackexchange.com](https://cooking.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 102 | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: politics.stackexchange.com](https://politics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | 136 | Question title and body; id, URL and author kept per row. |
| [CLINC150 (plus), utterances as typed](https://huggingface.co/datasets/clinc/clinc_oos) | conversation | CC-BY-3.0 | 2026-12-05 | prompts may be republished | 1000 | Short asks to an assistant, outside the type grid. Never an utterance `clinc150` uses. Real user prompts: stricter cleaning. |
| [DataClaw session exports (Claude Code, Codex, Gemini CLI, OpenCode)](https://huggingface.co/datasets?other=dataclaw) | agent_tool_use | MIT | 2026-12-05 | prompts may be republished | 2000 | Prompts people typed to a coding agent, from sessions their owners published themselves; outside the type grid. 21 exports, each pinned to a commit (listed below). Real user prompts: stricter cleaning. |

## Coding-agent session exports

Each is one person's own sessions, exported with DataClaw and published by them under MIT.
At most 3 prompts come from one session, 120 from one project and 600 from one owner.

| Export | Commit | Rows used | Files read |
|---|---|---:|---|
| [peteromallet/my-dataclaw-data](https://huggingface.co/datasets/peteromallet/my-dataclaw-data/tree/37a53ac4d696dea4e29ec151d049b0a60a54350e) | `37a53ac4d696` | 549 | `claude/*.jsonl` (one file in 3), `codex/*.jsonl` (one file in 3) |
| [zhiyaowang/dataclaw-zhiyaowang](https://huggingface.co/datasets/zhiyaowang/dataclaw-zhiyaowang/tree/f5157333cbc22489661122a9bc5347b137144900) | `f5157333cbc2` | 187 | `conversations.jsonl` |
| [woctordho/dataclaw](https://huggingface.co/datasets/woctordho/dataclaw/tree/f097b4788f08422922c16826c29a1fc5758bb20d) | `f097b4788f08` | 261 | `conversations.jsonl` |
| [woctordho/dataclaw-windows](https://huggingface.co/datasets/woctordho/dataclaw-windows/tree/0ffa574690ed44f80648ccee7644fd7665a4d51f) | `0ffa574690ed` | 271 | `conversations.jsonl` |
| [tillg/dataclaw-tillg](https://huggingface.co/datasets/tillg/dataclaw-tillg/tree/a89cd3eae680c7e6bf56bbba3a6e4c300f8848f9) | `a89cd3eae680` | 180 | `conversations.jsonl` |
| [wop/my-personal-codex-data](https://huggingface.co/datasets/wop/my-personal-codex-data/tree/22e9073bd7991b4ef27b7660cbf6141106966f71) | `22e9073bd799` | 108 | `conversations.jsonl` |
| [gutenbergpbc/john-masterclass-cc](https://huggingface.co/datasets/gutenbergpbc/john-masterclass-cc/tree/9fe66122e3ca45a3dca51fcebc7d331dba372254) | `9fe66122e3ca` | 114 | `conversations.jsonl` |
| [michaelwaves/my-personal-codex-data](https://huggingface.co/datasets/michaelwaves/my-personal-codex-data/tree/2ac84737812defdc1b3a8482c4897205534ab327) | `2ac84737812d` | 229 | `conversations.jsonl` |
| [A99311/my-dataclaw-data](https://huggingface.co/datasets/A99311/my-dataclaw-data/tree/333b663a87188c1a76f09508b43d80fabc38e11e) | `333b663a8718` | 43 | `conversations.jsonl` |
| [nixjoe/new-cpu-260310](https://huggingface.co/datasets/nixjoe/new-cpu-260310/tree/1138b0882be9e306bb2b4276146e80abca68c37d) | `1138b0882be9` | 9 | `conversations.jsonl` |
| [nixjoe/new-cpu-260308](https://huggingface.co/datasets/nixjoe/new-cpu-260308/tree/7024125be5b368e07f5bad36d70eb862c567e702) | `7024125be5b3` | 0 | `conversations.jsonl` |
| [nixjoe/nes-cpu](https://huggingface.co/datasets/nixjoe/nes-cpu/tree/f500a7789f7b7c82ebff5a2894cbd61bd0936ec1) | `f500a7789f7b` | 0 | `conversations.jsonl` |
| [vaynelee/dataclaw-vaynelee](https://huggingface.co/datasets/vaynelee/dataclaw-vaynelee/tree/b92d400210a65d6f1f4acc1f9d9f49da9ffd2d02) | `b92d400210a6` | 13 | `conversations.jsonl` |
| [athenaresearch/dataclaw](https://huggingface.co/datasets/athenaresearch/dataclaw/tree/fd6ee0f00777ad973855063590db1d7412df4e2a) | `fd6ee0f00777` | 9 | `conversations.jsonl` |
| [DJTRIXUK/dataclaw-DJTRIXUK](https://huggingface.co/datasets/DJTRIXUK/dataclaw-DJTRIXUK/tree/821048832837a4fb9434994f9211919278093a90) | `821048832837` | 5 | `conversations.jsonl` |
| [parani01/dataclaw-parani01](https://huggingface.co/datasets/parani01/dataclaw-parani01/tree/98a7d6ffad5b3ea5272df4aab890e4d7ac87976f) | `98a7d6ffad5b` | 5 | `conversations.jsonl` |
| [sunsun123new/dataclaw-sunsun123new](https://huggingface.co/datasets/sunsun123new/dataclaw-sunsun123new/tree/f93f5476b723ab3a1484cc48cacd1cd761f715ef) | `f93f5476b723` | 7 | `conversations.jsonl` |
| [sinhaankur/my-personal-codex-data](https://huggingface.co/datasets/sinhaankur/my-personal-codex-data/tree/50fbf2bd5ac086f8d34554c9fe6a5b464b5991c0) | `50fbf2bd5ac0` | 3 | `conversations.jsonl` |
| [GolienHzmsr/dataclaw-GolienHzmsr](https://huggingface.co/datasets/GolienHzmsr/dataclaw-GolienHzmsr/tree/1c2289df58a5f77e09a0360956cb72682f4b269d) | `1c2289df58a5` | 3 | `conversations.jsonl` |
| [xuechengjiang/my-personal-codex-data](https://huggingface.co/datasets/xuechengjiang/my-personal-codex-data/tree/44e33a9ba9f261e0c69c00637f42b672cf2f7532) | `44e33a9ba9f2` | 1 | `conversations.jsonl` |
| [wuuski/my-personal-codex-data](https://huggingface.co/datasets/wuuski/my-personal-codex-data/tree/50d0d82b7867f66ad6ccd1bf004acbe281ea659e) | `50d0d82b7867` | 3 | `conversations.jsonl` |

Left out:

| Export | Why |
|---|---|
| MRiabov/dataclaw-march-26 | Its file is not valid JSON lines: 398 of the first 401 lines do not parse. |
| REXX-NEW/my-personal-codex-data | A copy of peteromallet's sessions, published by somebody else. 33 session ids are the same. |
| REXX-NEW/my-personal-claude-code-data | A copy of peteromallet's sessions, published by somebody else. |
| misterkerns/my-personal-claude-code-data | A copy of peteromallet's sessions, published by somebody else. |
| emperorfutures/dataclaw-code2 | A copy of peteromallet's sessions, published by somebody else. |
| Quaxicron/dataclaw-zhiyaowang | A copy of zhiyaowang's sessions, published by somebody else. |
| dharshanrai/optim-agent-corpus-harvest | Collected from other people's exports. |
| akenove/my-personal-codex-data | 199 of its 203 sessions are a chat bot's own traffic (openclaw). |
| peteromallet/dataclaw-peteromallet | The owner's older export; the newer one is read. |
| peteromallet/my-personal-codex-data | The same files as peteromallet/my-dataclaw-data. |
| masterda/my-personal-codex-data | No usable prompt: one typed turn, dropped in cleaning. |

## Excluded sources

| Source | Why |
|---|---|
| SNIPS, MASSIVE | Voice-assistant commands, many not requests at all (2026-11-28). |
| instruction-poems | Template text ("Write me a poem about Living,Arts & Sciences") (2026-11-28). |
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
