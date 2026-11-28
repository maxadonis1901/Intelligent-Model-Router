"""The source registry: every dataset the build reads, with its licence (docs/SPEC.md, Step 1).

data/SOURCES.md is generated from this list and EXCLUDED, so the two cannot drift. Licences were
checked on 2026-11-25 against each dataset card or repository. `republish=False` means "recipe only":
the rows may be used to train but the published dataset carries only their ids and a script.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass

from . import hf_sources as hf
from . import se_sources as se
from .record import Record

CHECKED = "2026-11-25"


@dataclass
class Source:
    key: str
    name: str
    url: str
    licence: str
    republish: bool
    fetch: Callable[[random.Random], list[Record]]
    types: tuple[str, ...] = ()
    llm_written: bool = False  # prompts written by a language model, not people (owner decision at Gate 1)
    real_user: bool = False  # prompts typed by members of the public: stricter cleaning
    notes: str = ""
    use: bool = True
    version: int = 1


def S(key, name, url, licence, republish, fetch, types, **kw) -> Source:
    return Source(key, name, url, licence, republish, fetch, tuple(types.split()), **kw)


HUB = "https://huggingface.co/datasets/"
SE_LICENCE = "CC BY-SA (2.5, 3.0 or 4.0 per post, kept on every row)"

SOURCES: list[Source] = [
    # backend_logic
    S("mbpp", "MBPP", HUB + "google-research-datasets/mbpp", "CC-BY-4.0", True, hf.mbpp, "backend_logic"),
    S("humaneval", "HumanEval", HUB + "openai/openai_humaneval", "MIT", True, hf.humaneval, "backend_logic"),
    S(
        "bigcodebench",
        "BigCodeBench (hard subset marks L4)",
        HUB + "bigcode/bigcodebench",
        "Apache-2.0",
        True,
        hf.bigcodebench,
        "backend_logic",
    ),
    S(
        "codealpaca",
        "CodeAlpaca-20k",
        HUB + "sahil2801/CodeAlpaca-20k",
        "CC-BY-4.0",
        True,
        hf.codealpaca,
        "backend_logic",
        llm_written=True,
        notes="Instructions written by text-davinci-003 (self-instruct).",
    ),
    S("apps", "APPS", HUB + "codeparrot/apps", "MIT", True, hf.apps, "backend_logic"),
    S(
        "codeforces",
        "Codeforces (open-r1)",
        HUB + "open-r1/codeforces",
        "CC-BY-4.0",
        True,
        hf.codeforces,
        "backend_logic",
        notes="Level from the problem rating.",
    ),
    # debugging and architecture_planning
    S(
        "humanevalpack",
        "HumanEvalFix (HumanEvalPack)",
        HUB + "bigcode/humanevalpack",
        "MIT",
        True,
        hf.humanevalpack,
        "debugging",
    ),
    S(
        "debugbench",
        "DebugBench",
        HUB + "Rtian/DebugBench",
        "Apache-2.0",
        False,
        hf.debugbench,
        "debugging",
        notes="Built from LeetCode problems; kept recipe only.",
    ),
    S(
        "swebench-verified",
        "SWE-bench Verified",
        HUB + "princeton-nlp/SWE-bench_Verified",
        "MIT",
        True,
        hf.swebench_verified,
        "debugging",
        notes="Level from the annotated fix time.",
    ),
    S(
        "swebench",
        "SWE-bench",
        HUB + "princeton-nlp/SWE-bench",
        "MIT",
        True,
        hf.swebench,
        "debugging architecture_planning",
        notes="Issue text from public GitHub repos; level from the gold patch size.",
    ),
    # devops_shell, frontend_ui
    S("nl2bash", "NL2Bash", HUB + "jiacheng-ye/nl2bash", "MIT", True, hf.nl2bash, "devops_shell"),
    S(
        "nl2sh-alfa",
        "NL2SH-ALFA",
        HUB + "westenfelder/NL2SH-ALFA",
        "MIT",
        True,
        hf.nl2sh_alfa,
        "devops_shell",
    ),
    S(
        "commitpackft",
        "CommitPackFT (CSS, SCSS, Vue, JSX, HTML, shell, Dockerfile)",
        HUB + "bigcode/commitpackft",
        "MIT (dataset); each file keeps its repository's permissive licence",
        True,
        hf.commitpack,
        "frontend_ui devops_shell",
        notes="Real commit messages applied to the file before the commit.",
    ),
    # data_sql
    S("spider", "Spider", HUB + "xlangai/spider", "CC-BY-SA-4.0", True, hf.spider, "data_sql"),
    S("bird", "BIRD dev", HUB + "birdsql/bird_sql_dev_20251106", "CC-BY-SA-4.0", True, hf.bird, "data_sql"),
    S("ds1000", "DS-1000", HUB + "xlangai/DS-1000", "CC-BY-SA-4.0", True, hf.ds1000, "data_sql"),
    S(
        "sql-create-context",
        "sql-create-context",
        HUB + "b-mc2/sql-create-context",
        "CC-BY-4.0",
        True,
        hf.sql_create_context,
        "data_sql",
    ),
    S(
        "spider2-lite",
        "Spider 2.0-lite",
        HUB + "xlangai/spider2-lite",
        "MIT",
        True,
        hf.spider2_lite,
        "data_sql",
    ),
    # code_explain_review
    S(
        "codesearchnet",
        "CodeSearchNet",
        HUB + "code-search-net/code_search_net",
        "Per repository (permissive)",
        True,
        hf.codesearchnet,
        "code_explain_review",
    ),
    # math_quant
    S("gsm8k", "GSM8K", HUB + "openai/gsm8k", "MIT", True, hf.gsm8k, "math_quant"),
    S(
        "omni-math",
        "Omni-MATH",
        HUB + "KbsdJames/Omni-MATH",
        "Apache-2.0",
        True,
        hf.omni_math,
        "math_quant",
        notes="Level from the dataset's 1-10 difficulty.",
    ),
    S("theoremqa", "TheoremQA", HUB + "TIGER-Lab/TheoremQA", "MIT", True, hf.theoremqa, "math_quant"),
    S("u-math", "U-MATH", HUB + "toloka/u-math", "MIT", True, hf.u_math, "math_quant"),
    S("aime", "AIME 1983-2024", HUB + "di-zhang-fdu/AIME_1983_2024", "MIT", True, hf.aime, "math_quant"),
    S(
        "numinamath",
        "NuminaMath-1.5 (human-written sources only)",
        HUB + "project-numina/NuminaMath-1.5",
        "Apache-2.0",
        True,
        hf.numinamath,
        "math_quant",
    ),
    S("deepmath", "DeepMath-103K", HUB + "zwhe99/DeepMath-103K", "MIT", True, hf.deepmath, "math_quant"),
    # general_knowledge (and some math)
    S("mmlu", "MMLU", HUB + "cais/mmlu", "MIT", True, hf.mmlu, "general_knowledge math_quant"),
    S(
        "mmlu-pro",
        "MMLU-Pro",
        HUB + "TIGER-Lab/MMLU-Pro",
        "MIT",
        True,
        hf.mmlu_pro,
        "general_knowledge math_quant",
    ),
    S("arc", "AI2 ARC", HUB + "allenai/ai2_arc", "CC-BY-SA-4.0", True, hf.arc, "general_knowledge"),
    S(
        "medqa",
        "MedQA (USMLE, 4 options)",
        HUB + "GBaker/MedQA-USMLE-4-options",
        "CC-BY-4.0",
        True,
        hf.medqa,
        "general_knowledge",
    ),
    S(
        "medmcqa",
        "MedMCQA",
        HUB + "openlifescienceai/medmcqa",
        "Apache-2.0",
        True,
        hf.medmcqa,
        "general_knowledge",
    ),
    S(
        "supergpqa",
        "SuperGPQA",
        HUB + "m-a-p/SuperGPQA",
        "ODC-BY",
        True,
        hf.supergpqa,
        "general_knowledge math_quant",
    ),
    S(
        "barexam-qa",
        "BarExam QA",
        HUB + "reglab/barexam_qa",
        "CC-BY-SA-4.0",
        True,
        hf.barexam,
        "general_knowledge",
    ),
    # reasoning
    S(
        "commonsense-qa",
        "CommonsenseQA",
        HUB + "tau/commonsense_qa",
        "MIT",
        True,
        hf.commonsense_qa,
        "reasoning",
    ),
    S("strategyqa", "StrategyQA", HUB + "ChilleD/StrategyQA", "MIT", True, hf.strategyqa, "reasoning"),
    S("hotpotqa", "HotpotQA", HUB + "hotpotqa/hotpot_qa", "CC-BY-SA-4.0", True, hf.hotpotqa, "reasoning"),
    S("musique", "MuSiQue", HUB + "dgslibisey/MuSiQue", "CC-BY-4.0", True, hf.musique, "reasoning"),
    S("folio", "FOLIO", HUB + "tasksource/folio", "CC-BY-SA-4.0", True, hf.folio, "reasoning"),
    S("ar-lsat", "AR-LSAT", HUB + "olegbask/AR-LSAT", "MIT", True, hf.ar_lsat, "reasoning"),
    S("lsat-lr", "AGIEval LSAT-LR", HUB + "hails/agieval-lsat-lr", "MIT", True, hf.lsat_lr, "reasoning"),
    S("musr", "MuSR", HUB + "TAUR-Lab/MuSR", "CC-BY-4.0", True, hf.musr, "reasoning"),
    # writing_editing
    S("coedit", "CoEdIT", HUB + "grammarly/coedit", "Apache-2.0", True, hf.coedit, "writing_editing"),
    S(
        "dolly",
        "databricks-dolly-15k",
        HUB + "databricks/databricks-dolly-15k",
        "CC-BY-SA-3.0",
        True,
        hf.dolly,
        "writing_editing creative general_knowledge reasoning",
    ),
    S(
        "gov-report",
        "GovReport",
        HUB + "launch/gov_report",
        "CC-BY-4.0",
        True,
        hf.gov_report,
        "writing_editing",
    ),
    S(
        "cnn-dailymail",
        "CNN / Daily Mail",
        HUB + "abisee/cnn_dailymail",
        "Apache-2.0 (articles are news copyright)",
        False,
        hf.cnn_dailymail,
        "writing_editing",
        notes="News articles stay recipe only.",
    ),
    S(
        "xsum",
        "XSum",
        HUB + "EdinburghNLP/xsum",
        "CC-BY-SA-4.0 (articles are BBC copyright)",
        False,
        hf.xsum,
        "writing_editing",
        notes="BBC articles stay recipe only.",
    ),
    S(
        "opus-100",
        "OPUS-100",
        HUB + "Helsinki-NLP/opus-100",
        "Mixed per corpus",
        False,
        hf.opus100,
        "writing_editing",
        notes="Mixed upstream licences: recipe only.",
    ),
    # creative
    S(
        "writingprompts",
        "WritingPrompts",
        HUB + "euclaise/writingprompts",
        "MIT (dataset card)",
        True,
        hf.writingprompts,
        "creative",
    ),
    S(
        "instruction-poems",
        "instruction-poems",
        HUB + "checkai/instruction-poems",
        "CC-BY-4.0",
        True,
        hf.instruction_poems,
        "creative",
    ),
    # agent_tool_use
    S(
        "xlam",
        "xLAM function calling 60k (via argilla/apigen-function-calling)",
        HUB + "argilla/apigen-function-calling",
        "CC-BY-4.0",
        True,
        hf.xlam,
        "agent_tool_use",
        llm_written=True,
        notes="Queries generated by APIGen; read from the ungated Argilla copy.",
    ),
    S(
        "glaive",
        "glaive-function-calling-v2",
        HUB + "glaiveai/glaive-function-calling-v2",
        "Apache-2.0",
        True,
        hf.glaive,
        "agent_tool_use",
        llm_written=True,
    ),
    S(
        "hermes-fc",
        "Hermes function calling v1",
        HUB + "NousResearch/hermes-function-calling-v1",
        "Apache-2.0",
        True,
        hf.hermes,
        "agent_tool_use",
        llm_written=True,
    ),
    S(
        "toolbench",
        "ToolBench",
        HUB + "tuandunghcmut/toolbench-v1",
        "Apache-2.0",
        True,
        hf.toolbench,
        "agent_tool_use",
        llm_written=True,
    ),
    S(
        "toolace",
        "ToolACE",
        HUB + "Team-ACE/ToolACE",
        "Apache-2.0",
        True,
        hf.toolace,
        "agent_tool_use",
        llm_written=True,
    ),
    S(
        "when2call",
        "When2Call",
        HUB + "nvidia/When2Call",
        "CC-BY-4.0",
        True,
        hf.when2call,
        "agent_tool_use",
        llm_written=True,
    ),
    # conversation
    S(
        "oasst2",
        "OpenAssistant oasst2 (first turns)",
        HUB + "OpenAssistant/oasst2",
        "Apache-2.0",
        True,
        hf.oasst2,
        "conversation",
        real_user=True,
    ),
    S("soda", "SODA", HUB + "allenai/soda", "CC-BY-4.0", True, hf.soda, "conversation", llm_written=True),
    S(
        "wildchat",
        "WildChat-1M (first user turns, English, not toxic or redacted)",
        HUB + "allenai/WildChat-1M",
        "ODC-BY-1.0",
        True,
        se.wildchat,
        "conversation writing_editing creative general_knowledge",
        real_user=True,
    ),
]


def _se_source(site: se.Site) -> Source:
    def fetch(rng: random.Random, site: se.Site = site) -> list[Record]:
        return se.stack_exchange_site(site, rng)

    name = site.site.split(".")[0]
    one = site.typer(set(), "")
    types = (one,) if one else ("frontend_ui", "data_sql", "devops_shell", "debugging", "backend_logic")
    return Source(
        f"se-{name}",
        f"Stack Exchange: {site.site}",
        f"https://{site.site}",
        SE_LICENCE,
        True,
        fetch,
        types,
        notes="Question title and body; id, URL and author kept per row.",
    )


SOURCES += [_se_source(s) for s in se.SITES]

# Generated prompts. They do not go through fetch: the build makes them from the seed.
GENERATED = [
    (
        "imr-templates",
        "Frontend task templates",
        "MIT (written for this project)",
        "Hand-written templates with slots; marked synthetic, at most 30% of frontend_ui.",
    ),
    (
        "imr-short-agent",
        "Short agent prompts",
        "MIT (written for this project)",
        'Hand-written short agent prompts ("run the tests", "push it") at L1.',
    ),
]

EXCLUDED: list[tuple[str, str]] = [
    ("LMSYS-Chat-1M", "Its licence forbids redistribution; the brief rules it out."),
    ("MATH (hendrycks/competition_math) and its mirrors", "Taken down after a DMCA notice."),
    ("GPQA", "Carries a canary string asking not to train on it."),
    ("Humanity's Last Exam", "Carries a canary string."),
    ("Terminal-Bench", "Carries a canary string."),
    ("SciQ", "CC BY-NC 3.0: non-commercial."),
    ("ScienceQA", "CC BY-NC-SA 4.0: non-commercial."),
    ("LogiQA 2.0", "CC BY-NC-SA 4.0: non-commercial."),
    ("JFLEG", "CC BY-NC-SA 4.0: non-commercial."),
    ("UGPhysics", "CC BY-NC-SA 4.0: non-commercial."),
    ("no_robots", "CC BY-NC 4.0: non-commercial."),
    ("DailyDialog", "CC BY-NC-SA 4.0: non-commercial."),
    ("EmpatheticDialogues", "CC BY-NC 4.0: non-commercial."),
    ("BIG-Bench Hard", "Carries the BIG-bench canary string."),
    ("LiveCodeBench", "Problems scraped from contest sites with unclear terms; not needed."),
    ("CodeXGLUE", "Mixed upstream licences; CodeSearchNet is used directly instead."),
    ("legalbench", "Per-task licences, several non-commercial."),
    ("FinQA", "Hosted on GitHub only; MMLU-Pro and SuperGPQA cover the same cells."),
    (
        "arena-webdev-preferences",
        "Real user prompts but 654 MB of mostly model output; WildChat covers real users.",
    ),
]


def by_key() -> dict[str, Source]:
    return {s.key: s for s in SOURCES}


def check_registry() -> None:
    keys = [s.key for s in SOURCES]
    dupes = {k for k in keys if keys.count(k) > 1}
    if dupes:
        raise ValueError(f"duplicate source keys: {sorted(dupes)}")


check_registry()
