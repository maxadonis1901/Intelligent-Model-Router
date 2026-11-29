"""Adapters for task datasets on the Hugging Face Hub (docs/SPEC.md, Step 1, "Sources").

Each adapter returns candidate Records with a type_hint and a level_hint taken from what the source
says about itself (a difficulty field, a subset name, a rating), or from a stated proxy when it says
nothing. The source key, licence and id are filled in by fetch.py.
"""

from __future__ import annotations

import ast
import json
import random
import re
from collections import defaultdict

from . import hub
from .record import Record
from .wrap import multiple_choice, wrap

CELL_CAP = 1500  # most candidates kept per (type, level) per source: bounds cache size, plenty for 420


def rec(text: str, type_: str, level: str, sid: str | int, url: str = "", **extra) -> Record:
    return Record(
        text=text,
        type_hint=type_,
        level_hint=level,
        source="",
        source_id=str(sid),
        source_url=url,
        licence="",
        extra=extra,
    )


def cap(records: list[Record], rng: random.Random, n: int = CELL_CAP) -> list[Record]:
    cells: dict[tuple, list[Record]] = defaultdict(list)
    for r in records:
        cells[(r.type_hint, r.level_hint)].append(r)
    out = []
    for key in sorted(cells):
        items = cells[key]
        out += items if len(items) <= n else rng.sample(items, n)
    return out


def _list(value) -> list:
    """Columns that hold a list, sometimes serialised as a string."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        for parse in (json.loads, ast.literal_eval):
            try:
                v = parse(value)
                if isinstance(v, list):
                    return v
            except (ValueError, SyntaxError):
                pass
    return []


def _by_length(n: int, bounds: tuple[int, ...], levels: tuple[str, ...]) -> str:
    for b, lv in zip(bounds, levels, strict=False):
        if n <= b:
            return lv
    return levels[-1]


# ---------------------------------------------------------------- backend_logic


def mbpp(rng):
    out = []
    for split in ("train", "test", "validation", "prompt"):
        for r in hub.table("google-research-datasets/mbpp", f"full/{split}/0000.parquet"):
            lines = len(r["code"].strip().splitlines())
            out.append(
                rec(
                    wrap("code_task", r["text"], rng),
                    "backend_logic",
                    "L1" if lines <= 4 else "L2",
                    r["task_id"],
                    "https://github.com/google-research/google-research/tree/master/mbpp",
                )
            )
    return out


HUMANEVAL_ASK = (
    "Complete this function so it does what the docstring says:",
    "Implement this function:",
    "Fill in the body of this Python function:",
    "Write the code for this function based on its docstring:",
)


def humaneval(rng):
    return [
        rec(
            rng.choice(HUMANEVAL_ASK) + "\n\n" + r["prompt"],
            "backend_logic",
            "L2",
            r["task_id"],
            "https://github.com/openai/human-eval",
        )
        for r in hub.table("openai/openai_humaneval", "openai_humaneval/test/0000.parquet")
    ]


def bigcodebench(rng):
    hard = {
        r["task_id"]
        for r in hub.table("bigcode/bigcodebench-hard", "default/v0.1.4/0000.parquet", ["task_id"])
    }
    return [
        rec(
            r["instruct_prompt"],
            "backend_logic",
            "L4" if r["task_id"] in hard else "L3",
            r["task_id"],
            "https://huggingface.co/datasets/bigcode/bigcodebench",
        )
        for r in hub.table(
            "bigcode/bigcodebench", "default/v0.1.4/0000.parquet", ["task_id", "instruct_prompt"]
        )
    ]


def codealpaca(rng):
    out = []
    for i, r in enumerate(hub.table("sahil2801/CodeAlpaca-20k", "default/train/0000.parquet")):
        text = r["instruction"] + (("\n\n" + r["input"]) if (r.get("input") or "").strip() else "")
        out.append(rec(text, "backend_logic", "L1" if len(text) < 90 else "L2", i, llm_written=True))
    return cap(out, rng)


APPS_NAV = re.compile(r"^.*(PREVIOUS KATA|NEXT KATA|<\s*PREVIOUS|NEXT\s*>).*$", re.M)


def apps(rng):
    level = {"introductory": "L2", "interview": "L3", "competition": "L4"}
    out = []
    for split in ("train", "test"):
        rows = hub.table(
            "codeparrot/apps",
            f"all/{split}/0000.parquet",
            ["problem_id", "question", "difficulty", "url", "starter_code"],
        )
        for r in rows:
            if r["difficulty"] not in level:
                continue
            text = APPS_NAV.sub("", r["question"]).strip()
            if "[Image]" in text or not text:
                continue
            if (r.get("starter_code") or "").strip():
                text += "\n\nStart from:\n" + r["starter_code"]
            out.append(
                rec(
                    wrap("code_task", text, rng) if rng.random() < 0.3 else text,
                    "backend_logic",
                    level[r["difficulty"]],
                    f"{split}-{r['problem_id']}",
                    r.get("url") or "",
                )
            )
    return cap(out, rng)


def codeforces(rng):
    out = []
    for folder in ("default/partial-train", "default/partial-test", "default/train", "default/test"):
        for r in hub.numbered(
            "open-r1/codeforces",
            folder,
            ["id", "title", "description", "input_format", "output_format", "rating", "contest_id", "index"],
        ):
            rating = r.get("rating")
            if not rating or not r.get("description"):
                continue
            level = "L2" if rating <= 1200 else "L3" if rating <= 1900 else "L4" if rating <= 2300 else "L5"
            text = f"{r['title']}\n\n{r['description']}"
            if r.get("input_format"):
                text += f"\n\nInput\n{r['input_format']}"
            if r.get("output_format"):
                text += f"\n\nOutput\n{r['output_format']}"
            text = text.replace("$$$", "$")
            url = f"https://codeforces.com/problemset/problem/{r['contest_id']}/{r['index']}"
            out.append(rec(text, "backend_logic", level, r["id"], url, rating=rating))
    return cap(out, rng)


# ---------------------------------------------------------------- debugging and planning


def humanevalpack(rng):
    names = {"python": "Python", "js": "JavaScript", "java": "Java", "go": "Go", "cpp": "C++", "rust": "Rust"}
    out = []
    for lang, name in names.items():
        for r in hub.table("bigcode/humanevalpack", f"{lang}/test/0000.parquet"):
            code = (r.get("declaration") or "") + (r.get("buggy_solution") or "")
            text = wrap("fix_code", f"```\n{code.strip()}\n```", rng, lang=name)
            tests = (r.get("example_test") or "").strip()
            if tests and tests != "None" and rng.random() < 0.5:
                text += f"\n\nIt should pass these tests:\n```\n{tests}\n```"
            out.append(
                rec(
                    text,
                    "debugging",
                    "L2",
                    r["task_id"],
                    "https://huggingface.co/datasets/bigcode/humanevalpack",
                )
            )
    return out


def debugbench(rng):
    level = {"easy": "L2", "medium": "L3", "hard": "L4"}
    out = []
    for i, r in enumerate(hub.table("Rtian/DebugBench", "default/test/0000.parquet")):
        if r.get("level") not in level:
            continue
        lang = {"cpp": "C++", "python3": "Python", "java": "Java"}.get(
            r.get("language"), r.get("language") or ""
        )
        body = f"{r['question'].strip()}\n\n```\n{r['buggy_code'].strip()}\n```"
        out.append(
            rec(
                wrap("fix_code", body, rng, lang=lang),
                "debugging",
                level[r["level"]],
                f"{r.get('slug', i)}:{r.get('language')}:{r.get('subtype', i)}",
                "https://huggingface.co/datasets/Rtian/DebugBench",
            )
        )
    return out


SWE_LEVEL = {"<15 min fix": "L2", "15 min - 1 hour": "L3", "1-4 hours": "L4", ">4 hours": "L5"}
_FEATURE = re.compile(
    r"\b(feature request|enhancement|add support|support for|would be nice|proposal|allow .* to)\b", re.I
)


def swebench_verified(rng):
    out = []
    for r in hub.table(
        "princeton-nlp/SWE-bench_Verified",
        "default/test/0000.parquet",
        ["instance_id", "repo", "problem_statement", "difficulty"],
    ):
        level = SWE_LEVEL.get(r.get("difficulty"))
        if level:
            out.append(
                rec(
                    wrap("fix_issue", f"Repository: {r['repo']}\n\n{r['problem_statement']}", rng),
                    "debugging",
                    level,
                    r["instance_id"],
                    f"https://github.com/{r['repo']}",
                )
            )
    return out


def _patch_size(patch: str) -> tuple[int, int]:
    files = patch.count("diff --git")
    lines = sum(1 for ln in patch.splitlines() if ln[:1] in "+-" and not ln.startswith(("+++", "---")))
    return files, lines


def swebench(rng):
    """Full SWE-bench: bug reports to debugging, feature requests and large changes to planning."""
    out = []
    for split in ("test", "dev", "train"):
        for r in hub.numbered(
            "princeton-nlp/SWE-bench",
            f"default/{split}",
            ["instance_id", "repo", "problem_statement", "patch"],
        ):
            files, lines = _patch_size(r.get("patch") or "")
            stmt = f"Repository: {r['repo']}\n\n{r['problem_statement']}"
            url = f"https://github.com/{r['repo']}"
            if _FEATURE.search(r["problem_statement"][:1500]) or files >= 4:
                level = "L3" if lines < 40 else "L4" if files < 6 and lines < 300 else "L5"
                out.append(
                    rec(
                        wrap("plan_issue", stmt, rng),
                        "architecture_planning",
                        level,
                        r["instance_id"],
                        url,
                        patch_files=files,
                        patch_lines=lines,
                    )
                )
            else:
                level = "L2" if lines <= 4 else "L3" if lines <= 20 else "L4" if lines <= 120 else "L5"
                out.append(
                    rec(
                        wrap("fix_issue", stmt, rng),
                        "debugging",
                        level,
                        r["instance_id"],
                        url,
                        patch_files=files,
                        patch_lines=lines,
                    )
                )
    return cap(out, rng)


# ---------------------------------------------------------------- devops_shell


def nl2bash(rng):
    out = []
    for split in ("train", "validation", "test"):
        for i, r in enumerate(hub.table("jiacheng-ye/nl2bash", f"default/{split}/0000.parquet")):
            nl = r["nl"].strip().rstrip(".")
            level = "L1" if r["bash"].count("|") == 0 and len(r["bash"]) < 40 else "L2"
            out.append(
                rec(
                    wrap("shell", nl[0].lower() + nl[1:], rng),
                    "devops_shell",
                    level,
                    f"{split}-{i}",
                    "https://github.com/TellinaTool/nl2bash",
                )
            )
    return cap(out, rng)


def nl2sh_alfa(rng):
    out = []
    for cfg in ("train", "test"):
        for i, r in enumerate(hub.table("westenfelder/NL2SH-ALFA", f"{cfg}/train/0000.parquet")):
            level = {"0": "L1", "1": "L2", "2": "L3"}.get(str(r.get("difficulty")), "L2")
            nl = r["nl"].strip()
            out.append(
                rec(
                    wrap("shell", nl[0].lower() + nl[1:], rng),
                    "devops_shell",
                    level,
                    f"{cfg}-{i}",
                    "https://huggingface.co/datasets/westenfelder/NL2SH-ALFA",
                )
            )
    return out


# commitpackft: real commit messages applied to real files
COMMIT_LANGS = {
    "css": ("CSS", "frontend_ui"),
    "scss": ("SCSS", "frontend_ui"),
    "vue": ("Vue component", "frontend_ui"),
    "jsx": ("React component", "frontend_ui"),
    "html": ("HTML", "frontend_ui"),
    "shell": ("shell script", "devops_shell"),
    "dockerfile": ("Dockerfile", "devops_shell"),
}


def commitpack(rng):
    out = []
    for folder, (name, type_) in COMMIT_LANGS.items():
        path = hub.download("bigcode/commitpackft", f"data/{folder}/data.jsonl", revision="main")
        if path is None:
            continue
        with open(path, encoding="utf-8") as f:
            for line in f:
                r = json.loads(line)
                old, new, msg = (
                    r.get("old_contents") or "",
                    r.get("new_contents") or "",
                    r.get("message") or "",
                )
                if not old.strip() or len(msg) < 12 or len(old) > 5000:
                    continue
                changed = abs(len(new.splitlines()) - len(old.splitlines())) + sum(
                    1 for a, b in zip(old.splitlines(), new.splitlines(), strict=False) if a != b
                )
                level = "L1" if changed <= 2 else "L2" if changed <= 8 else "L3" if changed <= 40 else "L4"
                text = wrap(
                    "edit_file", f"```\n{old.strip()}\n```", rng, lang=name, task=msg.strip().split("\n")[0]
                )
                out.append(
                    rec(
                        text,
                        type_,
                        level,
                        f"{r['commit']}:{r.get('old_file', '')}",
                        f"https://github.com/{(r.get('repos') or '').split(',')[0]}/commit/{r['commit']}",
                        repo_licence=r.get("license"),
                    )
                )
    return cap(out, rng, 800)


# ---------------------------------------------------------------- data_sql

_SQL_HARD = re.compile(r"\b(INTERSECT|UNION|EXCEPT)\b|\(\s*SELECT", re.I)


def _spider_level(sql: str) -> str:
    joins = len(re.findall(r"\bJOIN\b", sql, re.I))
    parts = sum(
        bool(re.search(p, sql, re.I)) for p in (r"\bGROUP BY\b", r"\bORDER BY\b", r"\bHAVING\b", r"\bLIMIT\b")
    )
    if _SQL_HARD.search(sql):
        return "L4" if joins or parts >= 2 else "L3"
    return "L1" if joins == 0 and parts == 0 else "L2" if joins <= 1 and parts <= 2 else "L3"


def spider(rng):
    out = []
    for split in ("train", "validation"):
        for i, r in enumerate(
            hub.table("xlangai/spider", f"spider/{split}/0000.parquet", ["db_id", "query", "question"])
        ):
            q = f"In the {r['db_id'].replace('_', ' ')} database: {r['question']}"
            out.append(
                rec(
                    wrap("sql", q, rng),
                    "data_sql",
                    _spider_level(r["query"]),
                    f"{split}-{i}",
                    "https://yale-lily.github.io/spider",
                )
            )
    return cap(out, rng)


def bird(rng):
    level = {"simple": "L2", "moderate": "L3", "challenging": "L4"}
    out = []
    for r in hub.table("birdsql/bird_sql_dev_20251106", "default/dev_20251106/0000.parquet"):
        q = r["question"] + (f" (Hint: {r['evidence']})" if r.get("evidence") else "")
        out.append(
            rec(
                wrap("sql", f"Using the {r['db_id'].replace('_', ' ')} database: {q}", rng),
                "data_sql",
                level.get(r.get("difficulty"), "L3"),
                r["question_id"],
                "https://bird-bench.github.io/",
            )
        )
    return out


def ds1000(rng):
    out = []
    for i, r in enumerate(hub.table("xlangai/DS-1000", "default/test/0000.parquet", ["prompt", "metadata"])):
        meta = r["metadata"] if isinstance(r["metadata"], dict) else ast.literal_eval(str(r["metadata"]))
        text = re.sub(r"\n?A:\s*\n.*$", "", r["prompt"].replace("Problem:\n", "", 1), flags=re.S).strip()
        level = "L4" if meta.get("perturbation_type") == "Difficult-Rewrite" else "L3"
        out.append(
            rec(
                text,
                "data_sql" if meta.get("library") == "Pandas" else "ml_data_science",
                level,
                meta.get("problem_id", i),
                "https://ds1000-code-gen.github.io/",
                library=meta.get("library"),
            )
        )
    return out


def sql_create_context(rng):
    out = []
    for i, r in enumerate(hub.table("b-mc2/sql-create-context", "default/train/0000.parquet")):
        sql = r["answer"]
        level = "L1" if not re.search(r"\b(JOIN|GROUP BY|HAVING)\b|\(\s*SELECT", sql, re.I) else "L2"
        out.append(
            rec(
                wrap("sql_with_schema", r["question"], rng, schema=r["context"]),
                "data_sql",
                level,
                i,
                "https://huggingface.co/datasets/b-mc2/sql-create-context",
            )
        )
    return cap(out, rng)


def spider2_lite(rng):
    out = []
    for r in hub.table("xlangai/spider2-lite", "default/train/0000.parquet"):
        db = r.get("db") or ""
        dialect = (
            "SQLite"
            if str(r["instance_id"]).startswith("local")
            else (
                "BigQuery"
                if str(r["instance_id"]).startswith("bq")
                else "Snowflake"
                if str(r["instance_id"]).startswith("sf")
                else "SQL"
            )
        )
        level = "L4" if dialect == "SQLite" else "L5"
        out.append(
            rec(
                f"Write a {dialect} query against the {db} database: {r['question']}",
                "data_sql",
                level,
                r["instance_id"],
                "https://spider2-sql.github.io/",
            )
        )
    return out


# ---------------------------------------------------------------- code_explain_review


def codesearchnet(rng):
    out = []
    for lang in ("python", "javascript", "java", "go", "php", "ruby"):
        rows = hub.table(
            "code-search-net/code_search_net",
            f"{lang}/test/0000.parquet",
            [
                "repository_name",
                "func_path_in_repository",
                "func_name",
                "func_code_string",
                "func_code_url",
                "language",
            ],
        )
        rng.shuffle(rows)
        for r in rows[:1600]:
            code = r["func_code_string"]
            n = len(code.strip().splitlines())
            if n < 3:
                continue
            level = _by_length(n, (8, 20, 50, 120), ("L1", "L2", "L3", "L4", "L5"))
            kind = rng.choice(["explain_code", "explain_code", "review_code", "document_code"])
            out.append(
                rec(
                    wrap(kind, f"```{lang}\n{code.strip()}\n```", rng),
                    "code_explain_review",
                    level,
                    r["func_code_url"] or f"{r['repository_name']}:{r['func_name']}",
                    r["func_code_url"] or "",
                    lines=n,
                )
            )
    return cap(out, rng)


# ---------------------------------------------------------------- math_quant


def gsm8k(rng):
    out = []
    for split in ("train", "test"):
        for i, r in enumerate(hub.table("openai/gsm8k", f"main/{split}/0000.parquet")):
            steps = r["answer"].count("<<")
            out.append(
                rec(
                    r["question"],
                    "math_quant",
                    "L1" if steps <= 2 else "L2",
                    f"{split}-{i}",
                    "https://github.com/openai/grade-school-math",
                    steps=steps,
                )
            )
    return cap(out, rng)


def omni_math(rng):
    out = []
    for i, r in enumerate(
        hub.table("KbsdJames/Omni-MATH", "default/test/0000.parquet", ["problem", "difficulty", "source"])
    ):
        d = float(r["difficulty"])
        level = "L2" if d <= 2.5 else "L3" if d <= 5 else "L4" if d <= 7 else "L5"
        out.append(
            rec(
                r["problem"],
                "math_quant",
                level,
                i,
                "https://omni-math.github.io/",
                difficulty=d,
                origin=r.get("source"),
            )
        )
    return out


def theoremqa(rng):
    return [
        rec(r["Question"], "math_quant", "L3", i, "https://github.com/TIGER-AI-Lab/TheoremQA")
        for i, r in enumerate(
            hub.table("TIGER-Lab/TheoremQA", "default/test/0000.parquet", ["Question", "Picture"])
        )
        if not r.get("Picture")
    ]


def u_math(rng):
    return [
        rec(
            r["problem_statement"],
            "math_quant",
            "L3",
            r["uuid"],
            "https://huggingface.co/datasets/toloka/u-math",
            subject=r.get("subject"),
        )
        for r in hub.table(
            "toloka/u-math",
            "default/test/0000.parquet",
            ["uuid", "subject", "has_image", "problem_statement"],
        )
        if not r.get("has_image")
    ]


def aime(rng):
    return [
        rec(
            r["Question"],
            "math_quant",
            "L3" if int(r["Problem Number"]) <= 5 else "L4",
            r["ID"],
            "https://artofproblemsolving.com/wiki/index.php/AIME_Problems_and_Solutions",
        )
        for r in hub.table("di-zhang-fdu/AIME_1983_2024", "default/train/0000.parquet")
    ]


NUMINA_LEVEL = {
    "cn_k12": "L2",
    "amc_aime": "L3",
    "olympiads": "L4",
    "olympiads_ref": "L5",
    "inequalities": "L4",
    "number_theory": "L4",
    "cn_contest": "L3",
}


NUMBERING = re.compile(r"^\s*(Example|Problem|Task|Exercise)\s*\d+[\d.]*\s*[.,:)]?\s*")


def numinamath(rng):
    paths = [hub.remote("project-numina/NuminaMath-1.5", f"default/train/{i:04d}.parquet") for i in range(3)]
    light = [
        r
        for r in hub.scan(paths, ["source", "synthetic", "problem_is_valid", "question_type"])
        if r.get("source") in NUMINA_LEVEL and not r.get("synthetic") and r.get("problem_is_valid") == "Yes"
    ]
    by_level: dict[str, list[dict]] = defaultdict(list)
    for r in light:
        by_level[NUMINA_LEVEL[r["source"]]].append(r)
    chosen = [
        r for lv in sorted(by_level) for r in rng.sample(by_level[lv], min(CELL_CAP, len(by_level[lv])))
    ]
    hub.read_columns(chosen, ["problem"])
    out = []
    for r in chosen:
        path, g, i = r["_loc"]
        out.append(
            rec(
                NUMBERING.sub("", r["problem"], count=1).strip(),
                "math_quant",
                NUMINA_LEVEL[r["source"]],
                f"{path.rsplit('/', 1)[-1]}:{g}:{i}",
                "https://huggingface.co/datasets/project-numina/NuminaMath-1.5",
                origin=r["source"],
            )
        )
    return out


def deepmath(rng):
    paths = [hub.remote("zwhe99/DeepMath-103K", f"default/train/{i:04d}.parquet") for i in range(2)]
    light = list(hub.scan(paths, ["difficulty", "topic"]))
    by_level: dict[str, list[dict]] = defaultdict(list)
    for r in light:
        d = float(r.get("difficulty") or 0)
        by_level["L5" if d >= 8.5 else "L4" if d >= 7 else "L3"].append(r)
    chosen = [
        r for lv in sorted(by_level) for r in rng.sample(by_level[lv], min(CELL_CAP, len(by_level[lv])))
    ]
    hub.read_columns(chosen, ["question"])
    out = []
    for r in chosen:
        d = float(r.get("difficulty") or 0)
        path, g, i = r["_loc"]
        out.append(
            rec(
                r["question"],
                "math_quant",
                "L5" if d >= 8.5 else "L4" if d >= 7 else "L3",
                f"{path.rsplit('/', 1)[-1]}:{g}:{i}",
                "https://huggingface.co/datasets/zwhe99/DeepMath-103K",
                difficulty=d,
                llm_written=False,
            )
        )
    return out


# ---------------------------------------------------------------- MMLU family (knowledge and math)

MMLU_MATH = {
    "elementary_mathematics": "L1",
    "high_school_mathematics": "L2",
    "high_school_statistics": "L2",
    "college_mathematics": "L3",
    "econometrics": "L3",
    "abstract_algebra": "L4",
}
MMLU_TYPE = {
    "science_engineering": (
        "biology chemistry physics astronomy electrical_engineering conceptual_physics computer_science"
    ),
    "medical_health": "medicine clinical_knowledge nutrition anatomy virology human_aging medical_genetics",
    "law_finance": (
        "law jurisprudence accounting macroeconomics microeconomics marketing management business_ethics"
    ),
    "security": "computer_security",
    "ml_data_science": "machine_learning",
    "reasoning": "formal_logic logical_fallacies",
}
MMLU_L1 = {"miscellaneous", "global_facts"}
MMLU_L4 = {"professional_law", "professional_medicine", "professional_psychology", "professional_accounting"}


def _mmlu_type(subject: str) -> str:
    for type_, words in MMLU_TYPE.items():
        if any(subject == w or subject.endswith("_" + w) for w in words.split()):
            return type_
    return "general_knowledge"


def _mmlu_level(subject: str) -> tuple[str, str]:
    if subject in MMLU_MATH:
        return "math_quant", MMLU_MATH[subject]
    type_ = _mmlu_type(subject)
    if subject in MMLU_L1:
        return type_, "L1"
    if subject.startswith("high_school_"):
        return type_, "L2"
    if subject in MMLU_L4:
        return type_, "L4"
    return type_, "L3"


def mmlu(rng):
    out = []
    for split in ("test", "validation", "dev"):
        for i, r in enumerate(hub.table("cais/mmlu", f"all/{split}/0000.parquet")):
            type_, level = _mmlu_level(r["subject"])
            out.append(
                rec(
                    multiple_choice(r["question"], list(r["choices"]), rng),
                    type_,
                    level,
                    f"{split}-{r['subject']}-{i}",
                    "https://github.com/hendrycks/test",
                    subject=r["subject"],
                )
            )
    return cap(out, rng)


MMLU_PRO_TYPE = {
    "math": "math_quant",
    "physics": "science_engineering",
    "chemistry": "science_engineering",
    "biology": "science_engineering",
    "engineering": "science_engineering",
    "computer science": "science_engineering",
    "health": "medical_health",
    "law": "law_finance",
    "economics": "law_finance",
    "business": "law_finance",
}


def mmlu_pro(rng):
    out = []
    for split in ("test", "validation"):
        for r in hub.table(
            "TIGER-Lab/MMLU-Pro",
            f"default/{split}/0000.parquet",
            ["question_id", "question", "options", "category", "src"],
        ):
            src = r.get("src") or ""
            if src.startswith("ori_mmlu-"):
                type_, level = _mmlu_level(src[len("ori_mmlu-") :])
                level = {"L1": "L2", "L2": "L3", "L3": "L3", "L4": "L4"}[
                    level
                ]  # ten options, harder distractors
            else:
                type_, level = MMLU_PRO_TYPE.get(r["category"], "general_knowledge"), "L3"
            if r["category"] in MMLU_PRO_TYPE and type_ != "math_quant":
                type_ = MMLU_PRO_TYPE[r["category"]]
            out.append(
                rec(
                    multiple_choice(r["question"], list(r["options"]), rng),
                    type_,
                    level,
                    r["question_id"],
                    "https://github.com/TIGER-AI-Lab/MMLU-Pro",
                    category=r["category"],
                )
            )
    return cap(out, rng)


def arc(rng):
    out = []
    for cfg, level in (("ARC-Easy", "L1"), ("ARC-Challenge", "L2")):
        for split in ("train", "validation", "test"):
            for r in hub.table("allenai/ai2_arc", f"{cfg}/{split}/0000.parquet"):
                options = list(r["choices"]["text"])
                out.append(
                    rec(
                        multiple_choice(r["question"], options, rng),
                        "science_engineering",
                        level,
                        r["id"],
                        "https://allenai.org/data/arc",
                    )
                )
    return cap(out, rng)


def medqa(rng):
    out = []
    for split in ("train", "test"):
        for i, r in enumerate(hub.table("GBaker/MedQA-USMLE-4-options", f"default/{split}/0000.parquet")):
            opts = r["options"]
            options = [opts[k] for k in sorted(opts)] if isinstance(opts, dict) else list(opts)
            out.append(
                rec(
                    multiple_choice(r["question"], options, rng),
                    "medical_health",
                    "L4",
                    f"{split}-{i}",
                    "https://github.com/jind11/MedQA",
                )
            )
    return cap(out, rng)


def medmcqa(rng):
    out = []
    for r in hub.table("openlifescienceai/medmcqa", "default/validation/0000.parquet"):
        options = [r["opa"], r["opb"], r["opc"], r["opd"]]
        level = "L4" if len(r["question"]) > 250 else "L3"
        out.append(
            rec(
                multiple_choice(r["question"], options, rng),
                "medical_health",
                level,
                r["id"],
                "https://medmcqa.github.io/",
                subject=r.get("subject_name"),
            )
        )
    return out


SUPERGPQA_TYPE = {  # by discipline
    "Science": "science_engineering",
    "Engineering": "science_engineering",
    "Agronomy": "science_engineering",
    "Medicine": "medical_health",
    "Law": "law_finance",
    "Economics": "law_finance",
    "Management": "law_finance",
}


def supergpqa(rng):
    out = []
    for r in hub.table("m-a-p/SuperGPQA", "default/train/0000.parquet"):
        level = "L5" if r.get("difficulty") == "hard" else "L4"
        type_ = (
            "math_quant"
            if r.get("discipline") == "Science"
            and r.get("is_calculation")
            and r.get("field") in ("Mathematics", "Statistics")
            else SUPERGPQA_TYPE.get(r.get("discipline"), "general_knowledge")
        )
        out.append(
            rec(
                multiple_choice(r["question"], list(r["options"]), rng),
                type_,
                level,
                r["uuid"],
                "https://supergpqa.github.io/",
                field=r.get("field"),
            )
        )
    return cap(out, rng)


def barexam(rng):
    path = hub.download("reglab/barexam_qa", "data/qa/qa.csv", revision="main")
    if path is None:
        return []
    import csv

    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            stem = ((r.get("prompt") or "") + "\n\n" + (r.get("question") or "")).strip()
            options = [r.get(f"choice_{c}") for c in "abcd" if r.get(f"choice_{c}")]
            if stem and len(options) >= 2:
                out.append(
                    rec(
                        multiple_choice(stem, options, rng),
                        "law_finance",
                        "L4",
                        r.get("idx") or len(out),
                        "https://huggingface.co/datasets/reglab/barexam_qa",
                    )
                )
    return out


# ---------------------------------------------------------------- reasoning


def commonsense_qa(rng):
    out = []
    for split in ("train", "validation"):
        for r in hub.table("tau/commonsense_qa", f"default/{split}/0000.parquet"):
            out.append(
                rec(
                    multiple_choice(r["question"], list(r["choices"]["text"]), rng),
                    "reasoning",
                    "L1",
                    r["id"],
                    "https://www.tau-nlp.sites.tau.ac.il/commonsenseqa",
                )
            )
    return cap(out, rng)


def strategyqa(rng):
    out = []
    for split in ("train", "test"):
        for r in hub.table("ChilleD/StrategyQA", f"default/{split}/0000.parquet", ["qid", "question"]):
            out.append(
                rec(
                    r["question"] + rng.choice(["", " Answer yes or no and explain.", " Think it through."]),
                    "reasoning",
                    "L2",
                    r["qid"],
                    "https://allenai.org/data/strategyqa",
                )
            )
    return out


def hotpotqa(rng):
    level = {"easy": "L2", "medium": "L2", "hard": "L3"}
    out = []
    for r in hub.table(
        "hotpotqa/hotpot_qa", "distractor/validation/0000.parquet", ["id", "question", "level", "context"]
    ):
        ctx = r["context"]
        paras = [f"{t}: {''.join(s)}" for t, s in zip(ctx["title"], ctx["sentences"], strict=False)][:6]
        body = "\n\n".join(paras)
        out.append(
            rec(
                wrap("passages", body, rng, question=r["question"]),
                "reasoning",
                level.get(r["level"], "L2"),
                r["id"],
                "https://hotpotqa.github.io/",
            )
        )
    return cap(out, rng)


def musique(rng):
    out = []
    for r in hub.table("dgslibisey/MuSiQue", "default/validation/0000.parquet"):
        if not r.get("answerable"):
            continue
        hops = int(str(r["id"]).split("hop")[0]) if "hop" in str(r["id"]) else 2
        paras = _list(r["paragraphs"])
        support = [p for p in paras if p.get("is_supporting")]
        other = [p for p in paras if not p.get("is_supporting")]
        chosen = support + rng.sample(other, min(2, len(other)))
        rng.shuffle(chosen)
        body = "\n\n".join(f"{p['title']}: {p['paragraph_text']}" for p in chosen)
        out.append(
            rec(
                wrap("passages", body, rng, question=r["question"]),
                "reasoning",
                {2: "L2", 3: "L3"}.get(hops, "L4"),
                r["id"],
                "https://github.com/StonyBrookNLP/musique",
            )
        )
    return out


def folio(rng):
    out = []
    for split in ("train", "validation"):
        for r in hub.table("tasksource/folio", f"default/{split}/0000.parquet"):
            out.append(
                rec(
                    wrap("premises", r["premises"], rng, claim=r["conclusion"]),
                    "reasoning",
                    "L3",
                    r["example_id"],
                    "https://github.com/Yale-LILY/FOLIO",
                )
            )
    return out


def ar_lsat(rng):
    out = []
    for split in ("train", "validation", "test"):
        for i, r in enumerate(hub.table("olegbask/AR-LSAT", f"default/{split}/0000.parquet")):
            out.append(
                rec(
                    multiple_choice(f"{r['context']}\n\n{r['question']}", _list(r["answers"]), rng),
                    "reasoning",
                    "L4",
                    f"{split}-{i}",
                    "https://github.com/zhongwanjun/AR-LSAT",
                )
            )
    return out


def lsat_lr(rng):
    out = []
    for i, r in enumerate(hub.table("hails/agieval-lsat-lr", "default/test/0000.parquet")):
        options = [re.sub(r"^\([A-E]\)\s*", "", c) for c in _list(r["choices"])]
        q = re.sub(r"\s*Answer Choices:.*$", "", r["query"], flags=re.S)
        q = re.sub(r"^Q:\s*", "", q).strip()
        out.append(
            rec(
                multiple_choice(q, options, rng),
                "reasoning",
                "L3",
                i,
                "https://github.com/ruixiangcui/AGIEval",
            )
        )
    return out


def musr(rng):
    level = {"murder_mysteries": "L4", "object_placements": "L3", "team_allocation": "L4"}
    out = []
    for split, lv in level.items():
        for i, r in enumerate(hub.table("TAUR-Lab/MuSR", f"default/{split}/0000.parquet")):
            out.append(
                rec(
                    multiple_choice(f"{r['narrative']}\n\n{r['question']}", _list(r["choices"]), rng),
                    "reasoning",
                    lv,
                    f"{split}-{i}",
                    "https://github.com/Zayne-sprague/MuSR",
                )
            )
    return out


# ---------------------------------------------------------------- writing_editing


def coedit(rng):
    level = {
        "gec": "L1",
        "simplification": "L1",
        "paraphrase": "L2",
        "neutralize": "L2",
        "coherence": "L2",
        "clarity": "L2",
    }
    out = []
    for split in ("train", "validation"):
        for r in hub.table("grammarly/coedit", f"default/{split}/0000.parquet", ["_id", "task", "src"]):
            lv = level.get(r["task"], "L2")
            if len(r["src"]) > 400:
                lv = "L3"
            out.append(
                rec(r["src"], "writing_editing", lv, r["_id"], "https://github.com/vipulraheja/coedit")
            )
    return cap(out, rng)


DOLLY_TYPE = {
    "summarization": "summarization",
    "information_extraction": "extraction_classification",
    "creative_writing": "creative",
    "brainstorming": "creative",
    "open_qa": "general_knowledge",
    "general_qa": "general_knowledge",
    "closed_qa": "general_knowledge",
    "classification": "extraction_classification",
}


def dolly(rng):
    out = []
    for i, r in enumerate(hub.table("databricks/databricks-dolly-15k", "default/train/0000.parquet")):
        type_ = DOLLY_TYPE.get(r["category"])
        if not type_:
            continue
        ctx = (r.get("context") or "").strip()
        text = r["instruction"].strip() + (f"\n\n{ctx}" if ctx else "")
        n = len(text)
        level = "L1" if n < 200 else "L2" if n < 1500 else "L3"
        out.append(
            rec(
                text,
                type_,
                level,
                i,
                "https://huggingface.co/datasets/databricks/databricks-dolly-15k",
                category=r["category"],
            )
        )
    return cap(out, rng)


def paragraphs(doc: str, start: int, size: int) -> str:
    """Whole paragraphs (or, if the text has none, whole sentences) from about `start`, at most `size`."""
    sep = "\n" if doc.count("\n") >= 3 else ". "
    if start:
        cut = doc.find(sep, start)
        start = cut + len(sep) if cut != -1 else 0
    piece = doc[start : start + size]
    if start + size < len(doc):
        end = piece.rfind(sep)
        piece = piece[: end + (1 if sep == ". " else 0)] if end > 0 else piece
    return piece.strip()


def gov_report(rng):
    out = []
    for split in ("validation", "test"):
        for r in hub.table("launch/gov_report", f"plain_text/{split}/0000.parquet", ["id", "document"]):
            doc = r["document"].strip()
            if len(doc) < 2000:
                continue
            size, level = (rng.randint(1500, 2800), "L3") if rng.random() < 0.5 else (5500, "L4")
            piece = paragraphs(doc, rng.randrange(0, max(1, len(doc) - size)), size)
            if len(piece) < 1000:
                continue
            out.append(
                rec(
                    wrap("report", piece, rng),
                    "summarization",
                    level,
                    r["id"],
                    "https://gov-report-data.github.io/",
                )
            )
    return out


def cnn_dailymail(rng):
    out = []
    for r in hub.table("abisee/cnn_dailymail", "3.0.0/test/0000.parquet", ["id", "article"]):
        art = r["article"].strip()
        kind = "summarise_one_line" if rng.random() < 0.3 else "summarise"
        out.append(
            rec(
                wrap(kind, art, rng),
                "writing_editing",
                "L2" if len(art) < 3000 else "L3",
                r["id"],
                "https://github.com/abisee/cnn-dailymail",
            )
        )
    return cap(out, rng, 900)


def xsum(rng):
    out = []
    for r in hub.table("EdinburghNLP/xsum", "default/test/0000.parquet", ["id", "document"]):
        doc = r["document"].strip()
        out.append(
            rec(
                wrap("summarise_one_line", doc, rng),
                "writing_editing",
                "L2",
                r["id"],
                "https://github.com/EdinburghNLP/XSum",
            )
        )
    return cap(out, rng, 700)


OPUS = {
    "en-fr": "French",
    "de-en": "German",
    "en-es": "Spanish",
    "en-it": "Italian",
    "en-pt": "Portuguese",
    "en-ja": "Japanese",
    "en-zh": "Chinese",
    "en-hi": "Hindi",
    "ar-en": "Arabic",
}


def opus100(rng):
    out = []
    for pair, lang in OPUS.items():
        for i, r in enumerate(hub.table("Helsinki-NLP/opus-100", f"{pair}/test/0000.parquet")):
            en = r["translation"]["en"].strip()
            if len(en.split()) < 6:
                continue
            out.append(
                rec(
                    wrap("translate", en, rng, lang=lang),
                    "writing_editing",
                    "L1" if len(en) < 120 else "L2",
                    f"{pair}-{i}",
                    "https://opus.nlpl.eu/opus-100.php",
                )
            )
    return cap(out, rng, 700)


# ---------------------------------------------------------------- creative

_WP_TAG = re.compile(r"^\s*\[\s*(\w\w)\s*\]\s*")


def _detok(s: str) -> str:
    s = s.replace("<newline>", "\n").replace("`` ", '"').replace(" ''", '"')
    s = s.replace("``", '"').replace("''", '"')
    s = re.sub(r" ([,.!?;:)'])", r"\1", s)
    s = re.sub(r"\( ", "(", s)
    s = re.sub(r" n't", "n't", s)
    return re.sub(r"\s+", " ", s).strip()


def writingprompts(rng):
    out, seen = [], set()
    for split in ("validation", "test"):
        for r in hub.table("euclaise/writingprompts", f"default/{split}/0000.parquet", ["prompt"]):
            raw = r["prompt"]
            m = _WP_TAG.match(raw)
            tag = m.group(1).upper() if m else "WP"
            if tag in ("OT", "IP", "MP") or "nsfw" in raw.lower():
                continue
            text = _detok(_WP_TAG.sub("", raw))
            if text in seen or len(text) < 15:
                continue
            seen.add(text)
            level = "L3" if tag in ("CW", "EU") else ("L1" if len(text) < 60 else "L2")
            imperative = re.match(r"(?i)(write|describe|tell|create|compose)\b", text)
            out.append(
                rec(
                    text if imperative else wrap("creative", text, rng),
                    "creative",
                    level,
                    text[:80],
                    "https://huggingface.co/datasets/euclaise/writingprompts",
                    tag=tag,
                )
            )
    return cap(out, rng)


# ---------------------------------------------------------------- agent_tool_use


def _tool_list(tools) -> str:
    items = _list(tools) if not isinstance(tools, list) else tools
    lines = []
    for t in items:
        if isinstance(t, dict):
            t = t.get("function", t)
            lines.append(f"- {t.get('name', '?')}: {str(t.get('description', '')).strip()[:200]}")
    return "\n".join(lines)


def xlam(rng):
    out = []
    path = hub.remote("argilla/apigen-function-calling", "default/train/0000.parquet")
    for r in hub.scan([path], ["query", "tools", "answers", "id", "source"]):
        if r.get("source") not in (None, "xLAM", "xlam"):
            continue
        tools = _list(r["tools"])
        calls = _list(r["answers"])
        names = {c.get("name") for c in calls if isinstance(c, dict)}
        level = (
            "L1"
            if len(tools) <= 1 and len(calls) <= 1
            else "L3"
            if len(names) >= 2 and len(calls) >= 3
            else "L2"
        )
        text = wrap("tools", r["query"], rng, tools=_tool_list(tools)) if rng.random() < 0.8 else r["query"]
        out.append(
            rec(
                text,
                "agent_tool_use",
                level,
                r.get("id", len(out)),
                "https://huggingface.co/datasets/Salesforce/xlam-function-calling-60k",
                llm_written=True,
            )
        )
    return cap(out, rng)


def glaive(rng):
    out = []
    for i, r in enumerate(hub.table("glaiveai/glaive-function-calling-v2", "default/train/0000.parquet")):
        chat = r.get("chat") or ""
        if "<functioncall>" not in chat:
            continue
        m = re.search(r"USER:\s*(.*?)\s*(?:ASSISTANT:|$)", chat, re.S)
        if not m:
            continue
        funcs = re.findall(r'"name":\s*"([^"]+)",\s*"description":\s*"([^"]*)"', r.get("system") or "")
        tools = "\n".join(f"- {n}: {d}" for n, d in funcs)
        multi = chat.count("USER:") > 1
        out.append(
            rec(
                wrap("tools", m.group(1), rng, tools=tools),
                "agent_tool_use",
                "L2" if multi or len(funcs) > 1 else "L1",
                i,
                "https://huggingface.co/datasets/glaiveai/glaive-function-calling-v2",
                llm_written=True,
            )
        )
    return cap(out, rng)


HERMES_L3 = re.compile(r"(?i)software|cloud|security|iam|devops|database|financ|api")
HERMES_L4 = re.compile(r"(?i)trading|quantum|hpc|data cent|robot|blockchain|genomic")


def hermes(rng):
    out = []
    for cfg in ("func_calling_singleturn", "func_calling", "json_mode_agentic"):
        for r in hub.table("NousResearch/hermes-function-calling-v1", f"{cfg}/train/0000.parquet"):
            conv = (
                _list(r["conversations"]) if not isinstance(r["conversations"], list) else r["conversations"]
            )
            human = next((m.get("value") for m in conv if m.get("from") == "human"), None)
            if not human:
                continue
            cat = f"{r.get('category', '')} {r.get('subcategory', '')}"
            level = (
                "L4"
                if cfg == "json_mode_agentic" or HERMES_L4.search(cat)
                else "L3"
                if HERMES_L3.search(cat)
                else "L2"
            )
            tools = _tool_list(r.get("tools")) if r.get("tools") else ""
            text = wrap("tools", human, rng, tools=tools) if tools else human
            out.append(
                rec(
                    text,
                    "agent_tool_use",
                    level,
                    r.get("id") or f"{cfg}-{len(out)}",
                    "https://huggingface.co/datasets/NousResearch/hermes-function-calling-v1",
                    llm_written=True,
                    category=r.get("category"),
                )
            )
    return cap(out, rng)


def toolbench(rng):
    groups = {
        "g1_instruction": "L2",
        "g1_category": "L2",
        "g1_tool": "L2",
        "g2_instruction": "L3",
        "g2_category": "L3",
        "g3_instruction": "L4",
    }
    out = []
    for g, level in groups.items():
        for r in hub.table("tuandunghcmut/toolbench-v1", f"benchmark/{g}/0000.parquet"):
            apis = _list(r.get("api_list"))
            tools = "\n".join(
                f"- {a.get('tool_name')}.{a.get('api_name')}: {str(a.get('api_description', ''))[:150]}"
                for a in apis
                if isinstance(a, dict)
            )
            text = wrap("tools", r["query"], rng, tools=tools) if tools and rng.random() < 0.7 else r["query"]
            out.append(
                rec(
                    text,
                    "agent_tool_use",
                    level,
                    f"{g}-{r.get('query_id', len(out))}",
                    "https://github.com/OpenBMB/ToolBench",
                    llm_written=True,
                )
            )
    return out


def toolace(rng):
    out = []
    for i, r in enumerate(hub.table("Team-ACE/ToolACE", "default/train/0000.parquet")):
        conv = _list(r.get("conversations"))
        human = next((m.get("value") for m in conv if isinstance(m, dict) and m.get("from") == "user"), None)
        if not human or re.search(r"[\u4e00-\u9fff]", human):
            continue
        sys_ = r.get("system") or ""
        names = re.findall(r'"name":\s*"([^"]+)"', sys_)[:12]
        tools = "\n".join(f"- {n}" for n in names)
        calls = sum(
            m.get("from") == "assistant" and "[" in str(m.get("value", ""))[:3]
            for m in conv
            if isinstance(m, dict)
        )
        out.append(
            rec(
                wrap("tools", human, rng, tools=tools) if tools else human,
                "agent_tool_use",
                "L3" if calls > 1 or len(conv) > 4 else "L2",
                i,
                "https://huggingface.co/datasets/Team-ACE/ToolACE",
                llm_written=True,
            )
        )
    return cap(out, rng)


def when2call(rng):
    out = []
    for i, r in enumerate(hub.table("nvidia/When2Call", "train_sft/train/0000.parquet")):
        msgs = _list(r.get("messages"))
        human = next(
            (m.get("content") for m in msgs if isinstance(m, dict) and m.get("role") == "user"), None
        )
        if not human:
            continue
        tools = _tool_list(r.get("tools"))
        out.append(
            rec(
                wrap("tools", human, rng, tools=tools) if tools else human,
                "agent_tool_use",
                "L1",
                i,
                "https://huggingface.co/datasets/nvidia/When2Call",
                llm_written=True,
            )
        )
    return cap(out, rng, 600)


# ---------------------------------------------------------------- conversation

CHAT = re.compile(
    r"(?i)^(hi|hello|hey|good (morning|evening)|how are you|what's up|thanks|thank you|tell me a joke|"
    r"i feel|i'm feeling|i am feeling|can we talk|what do you think|do you|are you|i need advice|"
    r"how do i deal|should i|my (friend|partner|boyfriend|girlfriend|wife|husband|mom|dad|boss))"
)


def oasst2(rng):
    out = []
    for split in ("train", "validation"):
        for r in hub.table(
            "OpenAssistant/oasst2",
            f"default/{split}/0000.parquet",
            ["message_id", "parent_id", "text", "lang", "deleted", "review_result", "role", "detoxify"],
        ):
            if (
                r.get("parent_id")
                or r.get("lang") != "en"
                or r.get("deleted")
                or r.get("review_result") is False
            ):
                continue
            tox = (r.get("detoxify") or {}).get("toxicity") or 0
            if tox > 0.2:
                continue
            text = r["text"].strip()
            if not CHAT.search(text):
                continue
            level = "L1" if len(text) < 80 else "L2" if len(text) < 400 else "L3"
            out.append(
                rec(
                    text,
                    "conversation",
                    level,
                    r["message_id"],
                    "https://huggingface.co/datasets/OpenAssistant/oasst2",
                    real_user=True,
                )
            )
    return out


def oasst2_followups(rng):
    """Real short follow-ups: a prompter message that replies to the assistant, under 80 characters."""
    out = []
    for split in ("train", "validation"):
        for r in hub.table(
            "OpenAssistant/oasst2",
            f"default/{split}/0000.parquet",
            ["message_id", "parent_id", "text", "lang", "deleted", "review_result", "role", "detoxify"],
        ):
            if (
                not r.get("parent_id")
                or r.get("role") != "prompter"
                or r.get("lang") != "en"
                or r.get("deleted")
                or r.get("review_result") is False
            ):
                continue
            if ((r.get("detoxify") or {}).get("toxicity") or 0) > 0.2:
                continue
            text = r["text"].strip()
            if 2 <= len(text) <= 80:
                out.append(
                    rec(
                        text,
                        "conversation",
                        "L1",
                        r["message_id"],
                        "https://huggingface.co/datasets/OpenAssistant/oasst2",
                        followup=True,
                    )
                )
    return out


def soda(rng):
    out = []
    path = hub.remote("allenai/soda", "default/validation/0000.parquet")
    rows = list(hub.scan([path], ["original_index", "dialogue", "narrative", "relation"], limit=20000))
    for r in rng.sample(rows, min(3000, len(rows))):
        dlg = _list(r["dialogue"]) if not isinstance(r["dialogue"], list) else r["dialogue"]
        if not dlg:
            continue
        first = str(dlg[0]).strip()
        if rng.random() < 0.4 and r.get("narrative"):
            text, level = (
                f'Here is the situation: {r["narrative"]}\n\nThey say: "{first}"\nHow should I reply?',
                "L2",
            )
        else:
            text, level = first, "L1"
        out.append(
            rec(
                text,
                "conversation",
                level,
                r["original_index"],
                "https://huggingface.co/datasets/allenai/soda",
                llm_written=True,
            )
        )
    return out
