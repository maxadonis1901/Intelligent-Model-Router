"""Prompts whose real difficulty is known, to check that a complexity score means something.

Two public sets, each a different kind of evidence:

    EmbedLLM            exam questions, and how many of 112 open models got each one wrong
    SWE-bench Verified  real GitHub issues, and people's rating of the time a fix takes

Difficulty is only ever compared inside one group (one benchmark), never across groups: "GPQA is
harder than GSM8K" says nothing about whether a score can tell two physics questions apart.

EmbedLLM's commonsense and trick-question sets are left out (what makes those hard for a model is not
complexity), and so is every benchmark format that repeats questions already counted.
"""

from __future__ import annotations

import csv
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from statistics import mean

from ..dataset import hub
from ..dataset.clean import cap_length

EMBEDLLM_REPO = "RZ412/EmbedLLM"  # Apache-2.0
EMBEDLLM_REVISION = "266ae3e180ccb533c86afc9cfb2f5db99d171aea"
BENCHMARKS = ("gsm8k", "mmlu", "gpqa", "medmcqa", "logiqa")
_GPQA = re.compile(r"gpqa_(main|extended|diamond)_zeroshot")
# GPQA's three sets (main, extended, diamond) overlap and print one question's choices in different
# orders, so there two entries that start with the same 200 characters are one question. Elsewhere a
# shared opening is a shared passage or template ("Construct a complete truth table for ..."), and
# the questions under it are different ones.
REPEATS_QUESTIONS = frozenset({"gpqa"})
STEM_CHARS = 200

SWEBENCH_REPO = "princeton-nlp/SWE-bench_Verified"
SWEBENCH_FILE = "default/test/0000.parquet"
SWEBENCH_RATING = {"<15 min fix": 0.0, "15 min - 1 hour": 1.0, "1-4 hours": 2.0, ">4 hours": 3.0}


@dataclass(frozen=True)
class Outcome:
    source_id: str
    text: str
    group: str  # the benchmark; difficulty is comparable only inside it
    difficulty: float  # higher is harder


def benchmark(category: str) -> str | None:
    """The benchmark an EmbedLLM category belongs to, or None for one that is left out."""
    if category.startswith("mmlu_"):
        return "mmlu"
    if _GPQA.fullmatch(category):
        return "gpqa"
    return category if category in BENCHMARKS else None


def final_question(prompt: str) -> str:
    """The question a few-shot prompt ends with, without the worked examples before it."""
    last = prompt.rsplit("Question:", 1)[-1]
    return last.removesuffix("Answer:").strip()


def only_benchmark(categories: Iterable[str]) -> str | None:
    """The one kept benchmark every category of a question belongs to, or None when there is no such one."""
    found = {benchmark(c) for c in categories}
    return found.pop() if len(found) == 1 else None


def _stem(text: str) -> str:
    return " ".join(text.split())[:STEM_CHARS]


def read_embedllm(path: Path | str) -> list[Outcome]:
    """One Outcome per question of the five benchmarks, from a results file with one row per
    (question, model) and label 1 for a right answer.

    The file repeats some rows, a few with the other label. A model's answer to a question is the
    mean of its rows, so a repeat counts once and a contradiction counts as half right.
    """
    csv.field_size_limit(10**9)  # a few-shot prompt is one very long field
    text: dict[str, str] = {}
    categories: dict[str, set[str]] = defaultdict(set)
    right: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            pid = row["prompt_id"]
            text.setdefault(pid, row["prompt"])
            categories[pid].add(row["category"])
            right[pid][row["model_id"]].append(int(row["label"]))

    out: list[Outcome] = []
    seen: set[str] = set()
    for pid, prompt in text.items():
        group = only_benchmark(categories[pid])
        if group is None:
            continue
        asked = final_question(prompt) if group == "gsm8k" else prompt.strip()
        if group in REPEATS_QUESTIONS:
            stem = _stem(asked)
            if stem in seen:
                continue
            seen.add(stem)
        wrong = mean(1 - mean(labels) for labels in right[pid].values())
        out.append(Outcome(f"embedllm:{pid}", asked, group, wrong))
    return out


def embedllm(split: str = "val") -> list[Outcome]:
    """EmbedLLM's `val` questions (used by the bake-off) or its `test` questions (kept for the model)."""
    filename = f"{split}.csv"
    path = hub.download(EMBEDLLM_REPO, filename, EMBEDLLM_REVISION)
    if path is None:
        raise FileNotFoundError(f"{EMBEDLLM_REPO} has no {filename} at {EMBEDLLM_REVISION}")
    return read_embedllm(path)


def swebench() -> list[Outcome]:
    """Every SWE-bench Verified issue that people rated, as the prompt a coding agent would get."""
    columns = ["instance_id", "repo", "problem_statement", "difficulty"]
    return [
        Outcome(
            f"swebench:{row['instance_id']}",
            cap_length(f"Fix this issue in the repository {row['repo']}.\n\n{row['problem_statement']}"),
            "swebench",
            SWEBENCH_RATING[row["difficulty"]],
        )
        for row in hub.table(SWEBENCH_REPO, SWEBENCH_FILE, columns)
        if row.get("difficulty") in SWEBENCH_RATING
    ]
