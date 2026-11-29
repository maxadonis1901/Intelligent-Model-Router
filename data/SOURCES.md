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
| [MBPP](https://huggingface.co/datasets/google-research-datasets/mbpp) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [HumanEval](https://huggingface.co/datasets/openai/openai_humaneval) | backend_logic | MIT | 2026-11-25 | prompts may be republished | - |  |
| [BigCodeBench (hard subset marks L4)](https://huggingface.co/datasets/bigcode/bigcodebench) | backend_logic | Apache-2.0 | 2026-11-25 | prompts may be republished | - |  |
| [CodeAlpaca-20k](https://huggingface.co/datasets/sahil2801/CodeAlpaca-20k) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Instructions written by text-davinci-003 (self-instruct). Written by a language model. |
| [APPS](https://huggingface.co/datasets/codeparrot/apps) | backend_logic | MIT | 2026-11-25 | prompts may be republished | - |  |
| [Codeforces (open-r1)](https://huggingface.co/datasets/open-r1/codeforces) | backend_logic | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Level from the problem rating. |
| [HumanEvalFix (HumanEvalPack)](https://huggingface.co/datasets/bigcode/humanevalpack) | debugging | MIT | 2026-11-25 | prompts may be republished | - |  |
| [SWE-bench Verified](https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified) | debugging | MIT | 2026-11-25 | prompts may be republished | - | Level from the annotated fix time. |
| [SWE-bench](https://huggingface.co/datasets/princeton-nlp/SWE-bench) | debugging, architecture_planning | MIT | 2026-11-25 | prompts may be republished | - | Issue text from public GitHub repos; level from the gold patch size. |
| [NL2Bash](https://huggingface.co/datasets/jiacheng-ye/nl2bash) | devops_shell | MIT | 2026-11-25 | prompts may be republished | - |  |
| [NL2SH-ALFA](https://huggingface.co/datasets/westenfelder/NL2SH-ALFA) | devops_shell | MIT | 2026-11-25 | prompts may be republished | - |  |
| [CommitPackFT (CSS, SCSS, Vue, JSX, HTML, shell, Dockerfile)](https://huggingface.co/datasets/bigcode/commitpackft) | frontend_ui, devops_shell | MIT (dataset); each file keeps its repository's permissive licence | 2026-11-25 | prompts may be republished | - | Real commit messages applied to the file before the commit. |
| [Spider](https://huggingface.co/datasets/xlangai/spider) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [BIRD dev](https://huggingface.co/datasets/birdsql/bird_sql_dev_20251106) | data_sql | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [DS-1000](https://huggingface.co/datasets/xlangai/DS-1000) | data_sql, ml_data_science | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [sql-create-context](https://huggingface.co/datasets/b-mc2/sql-create-context) | data_sql | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [Spider 2.0-lite](https://huggingface.co/datasets/xlangai/spider2-lite) | data_sql | MIT | 2026-11-25 | prompts may be republished | - |  |
| [CodeSearchNet](https://huggingface.co/datasets/code-search-net/code_search_net) | code_explain_review | Per repository (permissive) | 2026-11-25 | prompts may be republished | - |  |
| [GSM8K](https://huggingface.co/datasets/openai/gsm8k) | math_quant | MIT | 2026-11-25 | prompts may be republished | - |  |
| [Omni-MATH](https://huggingface.co/datasets/KbsdJames/Omni-MATH) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Level from the dataset's 1-10 difficulty. |
| [TheoremQA](https://huggingface.co/datasets/TIGER-Lab/TheoremQA) | math_quant | MIT | 2026-11-25 | prompts may be republished | - |  |
| [U-MATH](https://huggingface.co/datasets/toloka/u-math) | math_quant | MIT | 2026-11-25 | prompts may be republished | - |  |
| [AIME 1983-2024](https://huggingface.co/datasets/di-zhang-fdu/AIME_1983_2024) | math_quant | MIT | 2026-11-25 | prompts may be republished | - |  |
| [NuminaMath-1.5 (human-written sources only)](https://huggingface.co/datasets/project-numina/NuminaMath-1.5) | math_quant | Apache-2.0 | 2026-11-25 | prompts may be republished | - |  |
| [DeepMath-103K](https://huggingface.co/datasets/zwhe99/DeepMath-103K) | math_quant | MIT | 2026-11-25 | prompts may be republished | - |  |
| [MMLU](https://huggingface.co/datasets/cais/mmlu) | general_knowledge, math_quant, science_engineering, medical_health, law_finance, security, ml_data_science, reasoning | MIT | 2026-11-25 | prompts may be republished | - |  |
| [MMLU-Pro](https://huggingface.co/datasets/TIGER-Lab/MMLU-Pro) | general_knowledge, math_quant, science_engineering, medical_health, law_finance | MIT | 2026-11-25 | prompts may be republished | - |  |
| [AI2 ARC](https://huggingface.co/datasets/allenai/ai2_arc) | science_engineering | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [MedQA (USMLE, 4 options)](https://huggingface.co/datasets/GBaker/MedQA-USMLE-4-options) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [MedMCQA](https://huggingface.co/datasets/openlifescienceai/medmcqa) | medical_health | Apache-2.0 | 2026-11-25 | prompts may be republished | - |  |
| [SuperGPQA](https://huggingface.co/datasets/m-a-p/SuperGPQA) | science_engineering, medical_health, law_finance, general_knowledge, math_quant | ODC-BY | 2026-11-25 | prompts may be republished | - |  |
| [BarExam QA](https://huggingface.co/datasets/reglab/barexam_qa) | law_finance | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [CommonsenseQA](https://huggingface.co/datasets/tau/commonsense_qa) | reasoning | MIT | 2026-11-25 | prompts may be republished | - |  |
| [StrategyQA](https://huggingface.co/datasets/ChilleD/StrategyQA) | reasoning | MIT | 2026-11-25 | prompts may be republished | - |  |
| [HotpotQA](https://huggingface.co/datasets/hotpotqa/hotpot_qa) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [MuSiQue](https://huggingface.co/datasets/dgslibisey/MuSiQue) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [FOLIO](https://huggingface.co/datasets/tasksource/folio) | reasoning | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [AR-LSAT](https://huggingface.co/datasets/olegbask/AR-LSAT) | reasoning | MIT | 2026-11-25 | prompts may be republished | - |  |
| [AGIEval LSAT-LR](https://huggingface.co/datasets/hails/agieval-lsat-lr) | reasoning | MIT | 2026-11-25 | prompts may be republished | - |  |
| [MuSR](https://huggingface.co/datasets/TAUR-Lab/MuSR) | reasoning | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [CoEdIT](https://huggingface.co/datasets/grammarly/coedit) | writing_editing | Apache-2.0 | 2026-11-25 | prompts may be republished | - |  |
| [databricks-dolly-15k](https://huggingface.co/datasets/databricks/databricks-dolly-15k) | summarization, extraction_classification, creative, general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | - |  |
| [GovReport](https://huggingface.co/datasets/launch/gov_report) | summarization | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - |  |
| [WritingPrompts](https://huggingface.co/datasets/euclaise/writingprompts) | creative | MIT (dataset card) | 2026-11-25 | prompts may be republished | - |  |
| [xLAM function calling 60k (via argilla/apigen-function-calling)](https://huggingface.co/datasets/argilla/apigen-function-calling) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Queries generated by APIGen; read from the ungated Argilla copy. Written by a language model. |
| [glaive-function-calling-v2](https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [Hermes function calling v1](https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [ToolBench](https://huggingface.co/datasets/tuandunghcmut/toolbench-v1) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [ToolACE](https://huggingface.co/datasets/Team-ACE/ToolACE) | agent_tool_use | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [When2Call](https://huggingface.co/datasets/nvidia/When2Call) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [OpenAssistant oasst2 (first turns)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Real user prompts: stricter cleaning. |
| [SODA](https://huggingface.co/datasets/allenai/soda) | conversation | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Written by a language model. |
| [WildChat-1M (first user turns, English, not toxic or redacted)](https://huggingface.co/datasets/allenai/WildChat-1M) | translation, summarization, extraction_classification, creative, writing_editing, conversation, general_knowledge | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | - | Real user prompts: stricter cleaning. |
| [WildChat-1M (later user turns under 80 characters)](https://huggingface.co/datasets/allenai/WildChat-1M) | conversation | ODC-BY-1.0 | 2026-11-25 | prompts may be republished | - | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [OpenAssistant oasst2 (later prompter turns under 80 characters)](https://huggingface.co/datasets/OpenAssistant/oasst2) | conversation | Apache-2.0 | 2026-11-25 | prompts may be republished | - | Short follow-up messages, outside the type grid. Real user prompts: stricter cleaning. |
| [NTREX-128 (news sentences, professional translations)](https://huggingface.co/datasets/mteb/NTREX) | translation | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py; the sentence is human-written. |
| [BillSum (US Congress and California bills)](https://huggingface.co/datasets/FiscalNote/billsum) | summarization | CC0-1.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py. |
| [BillSum train split, asked for structured fields](https://huggingface.co/datasets/FiscalNote/billsum) | extraction_classification | CC0-1.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py. |
| [Banking77](https://huggingface.co/datasets/PolyAI/banking77) | extraction_classification | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py. |
| [CLINC150 (plus)](https://huggingface.co/datasets/clinc/clinc_oos) | extraction_classification | CC-BY-3.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py. |
| [Few-NERD (supervised)](https://huggingface.co/datasets/DFKI-SLT/few-nerd) | extraction_classification | CC-BY-SA-4.0 | 2026-11-25 | prompts may be republished | - | Instruction line from wrap.py; sentences from Wikipedia. |
| [Mind2Web task descriptions](https://huggingface.co/datasets/osunlp/Multimodal-Mind2Web) | agent_tool_use | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Task text from Mind2Web (CC BY 4.0); read from the Multimodal-Mind2Web parquet, whose OpenRAIL terms cover its screenshots, which we do not use. |
| [PubMedQA (expert-labelled)](https://huggingface.co/datasets/qiaojin/PubMedQA) | medical_health | MIT | 2026-11-25 | prompts may be republished | - |  |
| [MedQuAD (NIH consumer health questions)](https://huggingface.co/datasets/lavita/MedQuAD) | medical_health | CC-BY-4.0 | 2026-11-25 | prompts may be republished | - | Licence from the original repo (abachaa/MedQuAD). |
| [Natural Questions (Google search queries)](https://huggingface.co/datasets/sentence-transformers/natural-questions) | general_knowledge | CC-BY-SA-3.0 | 2026-11-25 | prompts may be republished | - | Real user prompts: stricter cleaning. |
| [Stack Exchange: serverfault.com](https://serverfault.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: unix.stackexchange.com](https://unix.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: devops.stackexchange.com](https://devops.stackexchange.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: askubuntu.com](https://askubuntu.com) | devops_shell, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: softwareengineering.stackexchange.com](https://softwareengineering.stackexchange.com) | architecture_planning, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: codereview.stackexchange.com](https://codereview.stackexchange.com) | code_explain_review | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: math.stackexchange.com](https://math.stackexchange.com) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: mathoverflow.net](https://mathoverflow.net) | math_quant | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stats.stackexchange.com](https://stats.stackexchange.com) | math_quant, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: philosophy.stackexchange.com](https://philosophy.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: puzzling.stackexchange.com](https://puzzling.stackexchange.com) | reasoning | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cstheory.stackexchange.com](https://cstheory.stackexchange.com) | backend_logic | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ux.stackexchange.com](https://ux.stackexchange.com) | frontend_ui | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: dba.stackexchange.com](https://dba.stackexchange.com) | data_sql, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: physics.stackexchange.com](https://physics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: history.stackexchange.com](https://history.stackexchange.com) | general_knowledge, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: law.stackexchange.com](https://law.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: writers.stackexchange.com](https://writers.stackexchange.com) | writing_editing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: worldbuilding.stackexchange.com](https://worldbuilding.stackexchange.com) | creative | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: interpersonal.stackexchange.com](https://interpersonal.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: workplace.stackexchange.com](https://workplace.stackexchange.com) | conversation | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: stackoverflow.com](https://stackoverflow.com) | frontend_ui, data_sql, devops_shell, debugging, backend_logic, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: sqa.stackexchange.com](https://sqa.stackexchange.com) | testing | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: crypto.stackexchange.com](https://crypto.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: reverseengineering.stackexchange.com](https://reverseengineering.stackexchange.com) | security | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: datascience.stackexchange.com](https://datascience.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: ai.stackexchange.com](https://ai.stackexchange.com) | ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: chemistry.stackexchange.com](https://chemistry.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: biology.stackexchange.com](https://biology.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: engineering.stackexchange.com](https://engineering.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: electronics.stackexchange.com](https://electronics.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: astronomy.stackexchange.com](https://astronomy.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: earthscience.stackexchange.com](https://earthscience.stackexchange.com) | science_engineering | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: health.stackexchange.com](https://health.stackexchange.com) | medical_health | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: bioinformatics.stackexchange.com](https://bioinformatics.stackexchange.com) | science_engineering, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: money.stackexchange.com](https://money.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: economics.stackexchange.com](https://economics.stackexchange.com) | law_finance | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: quant.stackexchange.com](https://quant.stackexchange.com) | law_finance, testing, security, ml_data_science | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: skeptics.stackexchange.com](https://skeptics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: travel.stackexchange.com](https://travel.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: cooking.stackexchange.com](https://cooking.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |
| [Stack Exchange: politics.stackexchange.com](https://politics.stackexchange.com) | general_knowledge | CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row) | 2026-11-25 | prompts may be republished | - | Question title and body; id, URL and author kept per row. |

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
