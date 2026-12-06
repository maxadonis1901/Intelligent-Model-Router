"""The bake-off sample: the prompts every judge prompt version is tried on.

Three parts, each a different kind of evidence:

    ours      our own training prompts: the grid of types and levels, short asks, coding-agent prompts.
              Nothing is known about how hard they are; they show spread, ties and judge agreement.
    embedllm  exam questions, with the share of 112 open models that got each one wrong
    swebench  real GitHub issues, with people's rating of the time a fix takes

One prompt in six of every part is asked a second time, to see whether a judge repeats itself.

The sample is drawn once and saved. Every later command reads the saved file, so all versions, and
a rerun after a stop, see the same prompts.
"""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from ...dataset.clean import cap_length
from ...eval import outcomes
from ...eval.outcomes import Outcome
from ...shared import REPO_ROOT, dataset_config
from ..pipeline import Prompt, load_prompts
from ..store import read_jsonl, write_jsonl_atomic

DATASET = REPO_ROOT / "dataset" / "questions.jsonl"
OURS, EXAMS, ISSUES = "ours", "embedllm", "swebench"
PARTS = (OURS, EXAMS, ISSUES)
OUTSIDE_THE_DATASET = "bakeoff"  # the split of a prompt that is in no dataset split

Group = TypeVar("Group", bound=Hashable)
Item = TypeVar("Item")


@dataclass(frozen=True)
class Recipe:
    """How many prompts each part of the sample holds."""

    grid: int = 115  # five from each of the 23 types on the grid, spread over the levels
    short_ask: int = 15
    coding_agent: int = 20
    embedllm: int = 300
    swebench: int = 150
    repeat_one_in: int = 6

    @property
    def extra_pools(self) -> dict[str, int]:
        return {"short_ask": self.short_ask, "coding_agent": self.coding_agent}


def _interleave_levels(items: list[Prompt], rng: random.Random) -> list[Prompt]:
    """Shuffle within each level, then take one per level in turn, so a type's first picks span L1-L5."""
    by_level: dict[str, list[Prompt]] = defaultdict(list)
    for p in sorted(items, key=lambda p: p.id):
        by_level[p.level_hint].append(p)
    lanes = []
    for lv in sorted(by_level):
        lane = by_level[lv]
        rng.shuffle(lane)
        lanes.append(lane)
    out = []
    while any(lanes):
        for lane in lanes:
            if lane:
                out.append(lane.pop())
    return out


def pick_spread(prompts: list[Prompt], n: int, seed: int) -> list[Prompt]:
    """n training prompts spread evenly over types, and within each type over levels. Grid prompts only
    when there are any: outside the grid the type and level hints are placeholders."""
    pool = [p for p in prompts if p.split == "train"] or list(prompts)
    pool = [p for p in pool if p.pool == "grid"] or pool
    by_type: dict[str, list[Prompt]] = defaultdict(list)
    for p in pool:
        by_type[p.type_hint].append(p)
    rng = random.Random(seed)
    # queues are popped from the end, so reverse each interleaved list
    queues = [_interleave_levels(by_type[t], rng)[::-1] for t in sorted(by_type)]
    out: list[Prompt] = []
    while len(out) < n and any(queues):
        for q in queues:
            if q and len(out) < n:
                out.append(q.pop())
    return out


def even_take(sizes: Mapping[Group, int], n: int) -> dict[Group, int]:
    """How many to take from each group so that n are taken in all, as evenly as the sizes allow.

    The smallest group is served first: it gives an equal share, or all it has, and what it could
    not give is shared among the larger ones.
    """
    take: dict[Group, int] = {}
    left = n
    by_size = sorted(sizes.items(), key=lambda item: (item[1], item[0]))
    for served, (group, size) in enumerate(by_size):
        take[group] = min(size, left // (len(by_size) - served))
        left -= take[group]
    return take


def _enough(what: str, have: int, want: int) -> None:
    if have < want:
        raise ValueError(f"{what}: only {have} of {want} prompts to draw from")


def _draw(items: Sequence[Item], n: int, seed: int, what: str, key: Callable[[Item], str]) -> list[Item]:
    """n of `items`: the same ones for the same seed, whatever order they arrive in."""
    _enough(what, len(items), n)
    return random.Random(f"bakeoff:{seed}:{what}").sample(sorted(items, key=key), n)


def _ours(prompts: Iterable[Prompt], seed: int, recipe: Recipe) -> list[Prompt]:
    train = [p for p in prompts if p.split == "train"]
    picked = pick_spread([p for p in train if p.pool == "grid"], recipe.grid, seed)
    _enough("grid", len(picked), recipe.grid)
    for pool, n in recipe.extra_pools.items():
        picked += _draw([p for p in train if p.pool == pool], n, seed, pool, key=lambda p: p.id)
    return picked


def _spread(
    known: Iterable[Outcome], n: int, seed: int, part: str, stratum: Callable[[Outcome], Hashable]
) -> list[Outcome]:
    """n outcomes, taken as evenly as possible over the strata (the benchmarks, or the ratings)."""
    strata: dict[Hashable, list[Outcome]] = defaultdict(list)
    for outcome in known:
        strata[stratum(outcome)].append(outcome)
    take = even_take({s: len(members) for s, members in strata.items()}, n)
    _enough(part, sum(take.values()), n)
    return [
        outcome
        for s in sorted(strata)
        for outcome in _draw(strata[s], take[s], seed, f"{part}:{s}", key=lambda o: o.source_id)
    ]


def _our_row(p: Prompt) -> dict:
    return {
        "text": p.text,
        "part": OURS,
        "group": p.pool,
        "difficulty": None,
        "type_hint": p.type_hint,
        "level_hint": p.level_hint,
        "pool": p.pool,
        "split": p.split,
        "source_id": p.id,
    }


def _known_row(outcome: Outcome, part: str) -> dict:
    return {
        "text": outcome.text,
        "part": part,
        "group": outcome.group,
        "difficulty": outcome.difficulty,
        "type_hint": "",
        "level_hint": "",
        "pool": part,
        "split": OUTSIDE_THE_DATASET,
        "source_id": outcome.source_id,
    }


def _mark_repeats(rows: list[dict], seed: int, one_in: int) -> None:
    for part in PARTS:
        members = [row for row in rows if row["part"] == part]
        again = _draw(members, len(members) // one_in, seed, f"repeat:{part}", key=lambda row: row["id"])
        for row in members:
            row["repeat"] = any(row is chosen for chosen in again)


def build_sample(
    prompts: Iterable[Prompt],
    exams: Iterable[Outcome],
    issues: Iterable[Outcome],
    seed: int,
    recipe: Recipe = Recipe(),  # noqa: B008  (frozen, so one shared default is safe)
) -> list[dict]:
    """The sample as rows the labelling pipeline can read: ours first, then exams, then issues."""
    rows = [_our_row(p) for p in _ours(prompts, seed, recipe)]
    rows += [_known_row(o, EXAMS) for o in _spread(exams, recipe.embedllm, seed, EXAMS, lambda o: o.group)]
    rows += [
        _known_row(o, ISSUES) for o in _spread(issues, recipe.swebench, seed, ISSUES, lambda o: o.difficulty)
    ]
    rows = [{"id": f"bo-{number:04d}", **row} for number, row in enumerate(rows, start=1)]
    for row in rows:
        row["text"] = cap_length(row["text"])
    _mark_repeats(rows, seed, recipe.repeat_one_in)
    return rows


def counts(rows: Iterable[dict]) -> dict[str, int]:
    """How many prompts a sample holds: in all, in each part, and asked twice."""
    rows = list(rows)
    per_part = Counter(row["part"] for row in rows)
    return {
        "prompts": len(rows),
        **{part: per_part[part] for part in PARTS},
        "asked_twice": sum(row["repeat"] for row in rows),
    }


def draw_sample() -> list[dict]:
    """The real sample: our dataset, EmbedLLM's `val` questions, SWE-bench Verified's rated issues."""
    prompts = load_prompts([DATASET])
    return build_sample(prompts, outcomes.embedllm("val"), outcomes.swebench(), dataset_config()["seed"])


def saved_sample(path: Path, build: Callable[[], list[dict]] = draw_sample) -> list[dict]:
    """The sample kept in `path`; drawn with `build` and saved there the first time."""
    if not path.exists():
        write_jsonl_atomic(path, build())
    return read_jsonl(path)
