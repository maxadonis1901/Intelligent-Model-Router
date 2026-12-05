"""Made-up material for the bake-off tests: a dataset, exam questions, rated issues, a small recipe."""

import random

from imr_training.eval.outcomes import Outcome
from imr_training.labelling.bakeoff.sample import Recipe
from imr_training.labelling.pipeline import Prompt
from imr_training.shared import grid_types, levels

BOTH = ["claude", "openai"]
SMALL = Recipe(grid=23, short_ask=3, coding_agent=4, embedllm=20, swebench=12, repeat_one_in=3)
MEDIUM = Recipe(grid=46, short_ask=6, coding_agent=8, embedllm=100, swebench=48, repeat_one_in=4)
# Our own prompts as in the real sample (every level of every grid type), the rest kept small.
EVERY_LEVEL = Recipe(grid=115, short_ask=6, coding_agent=8, embedllm=100, swebench=48, repeat_one_in=4)


def dataset(per_cell: int = 2) -> list[Prompt]:
    """Prompts like the dataset's: the grid of types and levels, two more pools, rows outside training."""
    rows = [
        Prompt(f"imr-{t}-{lv}-{i}", f"A {t} prompt at {lv}, number {i}.", t, "train", lv, "grid")
        for t in grid_types()
        for lv in levels()
        for i in range(per_cell)
    ]
    rows += [Prompt(f"imr-ask-{i}", f"short ask {i}", "other", "train", "L1", "short_ask") for i in range(12)]
    rows += [
        Prompt(f"imr-code-{i}", f"fix test {i}", "debugging", "train", "L3", "coding_agent")
        for i in range(12)
    ]
    rows += [
        Prompt(f"imr-held-{i}", f"held out {i}", "other", "test", "L1", pool) for i, pool in enumerate(POOLS)
    ]
    return rows


POOLS = ("grid", "short_ask", "coding_agent")
BENCHMARKS = {"gsm8k": 30, "mmlu": 40, "gpqa": 30, "medmcqa": 30, "logiqa": 2}


def exams(sizes: dict[str, int] = BENCHMARKS, seed: int = 5) -> list[Outcome]:
    rng = random.Random(seed)
    return [
        Outcome(
            f"embedllm:{group}-{i}",
            f"{group} exam question {i}: " + "x" * rng.randrange(200),
            group,
            rng.random(),
        )
        for group, n in sizes.items()
        for i in range(n)
    ]


RATINGS = {0.0: 30, 1.0: 40, 2.0: 20, 3.0: 2}


def issues(sizes: dict[float, int] = RATINGS, seed: int = 6) -> list[Outcome]:
    rng = random.Random(seed)
    return [
        Outcome(
            f"swebench:repo-{rating:.0f}-{i}",
            f"Fix issue {rating:.0f}/{i}. " + "y" * rng.randrange(300),
            "swebench",
            rating,
        )
        for rating, n in sizes.items()
        for i in range(n)
    ]
