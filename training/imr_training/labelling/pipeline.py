"""Resumable labelling, one question at a time (docs/SPEC.md B5 and Step 2).

Each question goes to both judges at once through their normal APIs. The replies are saved every
SAVE_EVERY questions, and again whenever the run stops for any reason (an error, Ctrl-C). A rerun reads
what is saved and asks only what is still open, so nothing paid for is asked twice.

A run lives in one folder per judge prompt version, artifacts/labels/<version>/:

    manifest.json              the judge prompt version this folder belongs to
    replies/<judge>.jsonl      every reply, raw text and reported usage kept, one row per call
    labels.jsonl               the combined labels

A question's state per judge comes from its saved replies alone: `valid` once a reply can be read,
`needs_retry` after one unusable reply, `failed` after TRIES, `missing` before any. A folder belongs
to one judge prompt for good: a Labeller whose judges use another version is refused
(VersionMismatch), so replies to one prompt are never read as replies to another.

What was paid comes from the replies' reported usage; nothing stops for money.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from ..shared import REPO_ROOT
from .combine import combine, one_judge
from .costs import reply_cost
from .judge import Judge
from .parse import Label, ParseError, parse_label
from .prompt import check_version
from .store import read_jsonl, write_json_atomic, write_jsonl_atomic

LABELS_DIR = REPO_ROOT / "artifacts" / "labels"
STATES = ("valid", "needs_retry", "failed", "missing")
OPEN = ("needs_retry", "missing")  # states that still need a call
TRIES = 2  # calls per question and judge before an unusable answer counts as failed


@dataclass(frozen=True)
class Prompt:
    id: str
    text: str
    type_hint: str
    split: str
    level_hint: str = ""
    pool: str = "grid"  # grid, followup, short_ask or coding_agent (dataset/build.py)


def _prompt(row: dict) -> Prompt:
    """A dataset row as a prompt. Files written before pools existed mark only their follow-ups."""
    pool = row.get("pool") or ("followup" if row.get("followup") else "grid")
    return Prompt(row["id"], row["text"], row["type_hint"], row["split"], row.get("level_hint") or "", pool)


def load_prompts(paths: list[Path]) -> list[Prompt]:
    """Rows with id, text, type_hint and split, from .jsonl or .parquet files, in file order."""
    out: list[Prompt] = []
    for path in paths:
        if path.suffix == ".parquet":
            import pyarrow.parquet as pq

            rows = pq.read_table(path).to_pylist()
        else:
            rows = read_jsonl(path)
        out += [_prompt(r) for r in rows]
    dup = [k for k, n in Counter(p.id for p in out).items() if n > 1]
    if dup:
        raise ValueError(f"duplicate prompt ids, e.g. {dup[:3]}")
    return out


def _label(row: dict, version: str) -> Label | None:
    """The label in a saved reply to prompt `version`, or None if it has none that can be used."""
    if row.get("error"):
        return None
    try:
        return parse_label(row.get("text"), version)
    except ParseError:
        return None


class VersionMismatch(RuntimeError):
    """The judges, or the judges and the run folder, are on different judge prompt versions."""


def run_folders(parent: Path) -> list[Path]:
    """The run folders directly under `parent`: those with a run record or saved replies."""
    if not parent.is_dir():
        return []
    marks = ("manifest.json", "replies")
    return sorted(p for p in parent.iterdir() if p.is_dir() and any((p / m).exists() for m in marks))


def spent_usd(*roots: Path) -> dict[str, float]:
    """Dollars paid per judge in the run folders `roots`, from the replies' reported usage alone."""
    spent = Counter()
    for root in roots:
        for path in sorted((root / "replies").glob("*.jsonl")):
            spent[path.stem] += sum(reply_cost(r.get("usage"), r["model"]) for r in read_jsonl(path))
    return dict(spent)


class Labeller:
    def __init__(self, root: Path, judges: dict[str, Judge], prompts: list[Prompt]):
        self.root = Path(root)
        self.judges = judges
        versions = {name: j.version for name, j in judges.items()}
        if len(set(versions.values())) != 1:
            raise VersionMismatch(f"the judges must use one judge prompt version, got {versions}")
        self.version = check_version(next(iter(versions.values())))
        recorded = self.recorded_version()
        if recorded not in (None, self.version):
            raise VersionMismatch(
                f"{self.root} holds a run with judge prompt {recorded}, and this one uses {self.version}. "
                "Each version keeps its own folder; nothing was read or written."
            )
        self.prompts = {p.id: p for p in prompts}
        self.order = [p.id for p in prompts]

    # files ------------------------------------------------------------------------------------
    @property
    def manifest_path(self) -> Path:
        return self.root / "manifest.json"

    def recorded_version(self) -> str | None:
        """The judge prompt version this folder's run uses; None for a folder with no run yet."""
        if not self.manifest_path.exists():
            return None
        return json.loads(self.manifest_path.read_text(encoding="utf-8"))["prompt_version"]

    def claim(self) -> None:
        """Write this run's prompt version into the folder. Called before any reply is saved."""
        if not self.manifest_path.exists():
            write_json_atomic(self.manifest_path, {"prompt_version": self.version})

    def reply_file(self, judge: str) -> Path:
        return self.root / "replies" / f"{judge}.jsonl"

    def replies(self, judge: str) -> list[dict]:
        return read_jsonl(self.reply_file(judge))

    # state ------------------------------------------------------------------------------------
    def outcomes(self, judge: str) -> dict[str, tuple[str, Label | None]]:
        """Each question's state for one judge, from the saved replies only."""
        valid: dict[str, Label] = {}
        tries = Counter()
        for row in self.replies(judge):
            pid = row["prompt_id"]
            tries[pid] += 1
            label = _label(row, self.version)
            if label:
                valid.setdefault(pid, label)
        out = {}
        for pid in self.order:
            if pid in valid:
                out[pid] = ("valid", valid[pid])
            elif tries[pid] >= TRIES:
                out[pid] = ("failed", None)
            elif tries[pid]:
                out[pid] = ("needs_retry", None)
            else:
                out[pid] = ("missing", None)
        return out

    def open_questions(self, names: list[str]) -> list[tuple[str, dict[str, int]]]:
        """The questions still to ask, in file order: (id, {judge: calls it has already had})."""
        tries = {name: Counter(row["prompt_id"] for row in self.replies(name)) for name in names}
        states = {name: self.outcomes(name) for name in names}
        out = []
        for pid in self.order:
            need = {name: tries[name][pid] for name in names if states[name][pid][0] in OPEN}
            if need:
                out.append((pid, need))
        return out

    def done(self) -> int:
        """Questions every judge has finished with (a usable answer, or TRIES unusable ones)."""
        states = [self.outcomes(name) for name in self.judges]
        return sum(1 for pid in self.order if all(s[pid][0] not in OPEN for s in states))

    def spent_by_judge(self) -> dict[str, float]:
        """Dollars this run has paid so far per judge, from reported usage."""
        return spent_usd(self.root)

    def spent(self, judge: str | None = None) -> float:
        """Dollars this run has paid so far: one judge's, or all of it."""
        spent = self.spent_by_judge()
        return sum(spent.values()) if judge is None else spent.get(judge, 0.0)

    def status(self) -> dict:
        spent = self.spent_by_judge()
        judges = {}
        for name in self.judges:
            states = Counter(state for state, _ in self.outcomes(name).values())
            judges[name] = {s: states.get(s, 0) for s in STATES}
        return {
            "prompt_version": self.version,
            "prompts": len(self.order),
            "done": self.done(),
            "judges": judges,
            "spent_usd": {j: round(spent.get(j, 0.0), 4) for j in sorted({*self.judges, *spent})},
        }

    def build(self, judge_a: str, judge_b: str, path: Path | None = None) -> dict:
        """Combine both judges into labels.jsonl. Rows without two valid labels are kept, marked,
        with whatever the judge that did answer said."""
        oa, ob = self.outcomes(judge_a), self.outcomes(judge_b)
        rows, counts = [], Counter()
        for pid in self.order:
            p = self.prompts[pid]
            (sa, la), (sb, lb) = oa[pid], ob[pid]
            row = {"id": pid, "split": p.split, "type_hint": p.type_hint, "pool": p.pool}
            row["prompt_version"] = self.version
            if la and lb:
                row |= {"status": "ok"} | combine(la, lb)
            else:
                pending = {sa, sb} & {"needs_retry", "missing"}
                row |= {
                    "status": "pending" if pending else "failed",
                    "judge_states": {judge_a: sa, judge_b: sb},
                    **one_judge(la, "a"),
                    **one_judge(lb, "b"),
                }
            counts[row["status"]] += 1
            rows.append(row)
        write_jsonl_atomic(path or self.root / "labels.jsonl", rows)
        return dict(counts)


def percent(n: int, d: int) -> float:
    return round(100 * n / d, 2) if d else math.nan
