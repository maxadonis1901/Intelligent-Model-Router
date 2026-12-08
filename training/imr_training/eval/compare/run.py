"""The prompts, the saved answers, the spend caps, and the loop that asks.

Answers are kept in artifacts/compare/<scorer>.jsonl, one row per prompt, saved every 25 prompts. A
rerun asks only for what is missing, so nothing is paid twice. A prompt that will never get an answer
(a refusal, an unreadable reply) is saved with its error and not asked again.

Spend caps are per provider, in US dollars, from the environment (.env):

    IMR_COMPARE_CAP_ANTHROPIC   default 15
    IMR_COMPARE_CAP_OPENAI      default 15
    IMR_COMPARE_CAP_TYPESAFE    default 2

What was spent is summed from the saved answers' real token usage. Before each batch of 25, the batch's
cost is estimated (from the answers so far once there are some); a batch that could pass the cap is
not sent.
"""

from __future__ import annotations

import os
import random
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ...labelling.costs import price_for, reply_cost
from ...labelling.judge import AccessRefused, OutOfCredits, TransientError
from ...labelling.store import append_jsonl_rows, read_jsonl, write_jsonl_atomic
from ...pages import evenly
from ...shared import REPO_ROOT
from .scorers import EXAMS, FREE, INFO, OURS, PROVIDER_NAMES, Scored

FOLDER = REPO_ROOT / "artifacts" / "compare"
SAMPLE = FOLDER / "sample.jsonl"
BATCH = 25
DEFAULT_CAPS = {"anthropic": 15.0, "openai": 15.0, "typesafe": 2.0}
WORKERS = 6  # requests in flight per scorer
WAIT_LIMIT = 3600  # seconds a provider may stay down before the run stops
SEED = 20261207
# Our own prompts: how many from each pool of the test split, spread from the lowest flat score to the
# highest. The pools are small, so the short asks, follow-ups and coding-agent prompts get more than
# their share.
OURS_RECIPE = {"grid": 100, "coding_agent": 40, "short_ask": 30, "followup": 30}

# Exit codes, as the labelling scripts use them (scripts/labeling-lib.sh); 7 is new here
EXIT_DOWN, EXIT_CREDITS, EXIT_CAP, EXIT_REFUSED = 4, 6, 7, 12


class CapReached(RuntimeError):
    def __init__(self, provider: str, spent: float, cap: float, batch: float):
        self.provider, self.spent, self.cap, self.batch = provider, spent, cap, batch
        super().__init__(
            f"{PROVIDER_NAMES[provider]}: ${spent:.2f} spent, the next batch could cost about ${batch:.2f} "
            f"and the cap is ${cap:.2f}. Raise IMR_COMPARE_CAP_{provider.upper()} in .env to go on."
        )


class ProviderDown(TransientError):
    """A provider stayed unreachable for WAIT_LIMIT: the run stops (exit 4) instead of waiting on."""


# ---------------------------------------------------------------------------------------- sample


def build_sample(seed: int = SEED) -> list[dict]:
    """Every EmbedLLM test question not in our dataset, and 200 of our labelled test prompts."""
    from .. import data, outcomes
    from ..model_report import unseen

    rows = []
    everything = outcomes.embedllm("test")
    for o in unseen(everything, (r["text"] for r in data.read_jsonl(data.QUESTIONS))):
        rows.append(
            {"id": o.source_id, "set": EXAMS, "text": o.text, "group": o.group, "difficulty": o.difficulty}
        )
    rng = random.Random(seed)
    by_pool: dict[str, list] = defaultdict(list)
    for e in data.load("test"):
        by_pool[e.pool].append(e)
    for pool, n in OURS_RECIPE.items():
        items = sorted(by_pool.get(pool, []), key=lambda e: (e.complexity, e.id))
        rng.shuffle(picked := evenly(items, n))
        for e in picked:
            rows.append(
                {
                    "id": e.id,
                    "set": OURS,
                    "text": e.text,
                    "group": pool,
                    "complexity": e.complexity,
                    "flat_a": e.flat_a,
                    "flat_b": e.flat_b,
                }
            )
    return rows


def load_sample(path: Path = SAMPLE, build: Callable[[], list[dict]] = build_sample) -> list[dict]:
    """The saved sample, drawn and saved the first time, so every scorer and every rerun sees the same."""
    if not path.exists():
        write_jsonl_atomic(path, build())
    return read_jsonl(path)


# ---------------------------------------------------------------------------------------- store


def answers_file(name: str, folder: Path = FOLDER) -> Path:
    return folder / f"{name}.jsonl"


def answers(name: str, folder: Path = FOLDER) -> dict[str, dict]:
    """The saved row for each prompt id; a later row wins."""
    path = answers_file(name, folder)
    return {r["id"]: r for r in read_jsonl(path)} if path.exists() else {}


def wanted(name: str, sample: Sequence[dict], limit: int | None = None) -> list[dict]:
    """The prompts this scorer is run on: its sets, the first `limit` of each set when given."""
    out: list[dict] = []
    for s in INFO[name].sets:
        rows = [r for r in sample if r["set"] == s]
        out += rows[:limit] if limit is not None else rows
    return out


def row_cost(row: dict) -> float:
    model = INFO[row["scorer"]].model
    return reply_cost(row.get("usage"), model) if model else 0.0


def spent(folder: Path = FOLDER) -> dict[str, float]:
    """US dollars spent per provider, from every saved answer."""
    out: dict[str, float] = defaultdict(float)
    for name, info in INFO.items():
        if info.provider != FREE:
            out[info.provider] += sum(row_cost(r) for r in answers(name, folder).values())
    return dict(out)


def caps(env: Mapping[str, str] | None = None) -> dict[str, float]:
    values: Mapping[str, str] = os.environ if env is None else env
    out = {}
    for provider, default in DEFAULT_CAPS.items():
        raw = (values.get(f"IMR_COMPARE_CAP_{provider.upper()}") or "").strip()
        try:
            out[provider] = float(raw) if raw else default
        except ValueError:
            raise ValueError(
                f"IMR_COMPARE_CAP_{provider.upper()} must be a number of dollars, not {raw!r}"
            ) from None
    return out


def estimate(name: str, text: str) -> float:
    """A rough cost for one prompt before anything is known: about four characters a token."""
    info = INFO[name]
    if not info.model:
        return 0.0
    p = price_for(info.model)
    tokens_in = len(text) / 4 + info.extra_input + p.cache_read_factor * info.cached_input
    return (tokens_in * p.input + info.output * p.output) / 1_000_000


# ---------------------------------------------------------------------------------------- asking


def ask(
    scorer,
    text: str,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[Scored, float]:
    """One prompt, waited on through network trouble for up to WAIT_LIMIT. Returns the answer and the
    seconds the successful request took."""
    started, delay = clock(), 2.0
    while True:
        t0 = clock()
        try:
            got = scorer.score_one(text)
            return got, clock() - t0
        except TransientError as e:
            if clock() - started > WAIT_LIMIT:
                raise ProviderDown(f"{PROVIDER_NAMES[scorer.info.provider]}: {e}") from e
            sleep(delay)
            delay = min(60.0, delay * 2)


@dataclass
class Progress:
    done: int
    total: int
    spent: float


def run_paid(
    scorer,
    sample: Sequence[dict],
    cap: float,
    folder: Path = FOLDER,
    limit: int | None = None,
    workers: int = WORKERS,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    say: Callable[[Progress], None] = lambda _: None,
) -> Progress:
    """Ask `scorer` every prompt it has no saved answer for, BATCH at a time, saving after each batch.
    Raises CapReached, OutOfCredits, AccessRefused or ProviderDown after saving what was answered."""
    name, provider = scorer.info.name, scorer.info.provider
    path = answers_file(name, folder)
    have = answers(name, folder)
    todo = [r for r in wanted(name, sample, limit) if r["id"] not in have]
    total = len(have) + len(todo)
    costs = [row_cost(r) for r in have.values() if not r.get("error")]
    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        for i in range(0, len(todo), BATCH):
            batch = todo[i : i + BATCH]
            so_far = spent(folder).get(provider, 0.0)
            each = [
                max(sum(costs) / len(costs), estimate(name, r["text"]))
                if len(costs) >= 5
                else estimate(name, r["text"])
                for r in batch
            ]
            if so_far + sum(each) > cap:
                raise CapReached(provider, so_far, cap, sum(each))
            futures = [pool.submit(ask, scorer, r["text"], sleep, clock) for r in batch]
            rows, stop = [], None
            try:
                for r, f in zip(batch, futures, strict=True):
                    try:
                        got, seconds = f.result()
                    except (OutOfCredits, AccessRefused, ProviderDown) as e:
                        stop = stop or e
                        continue
                    row = {
                        "id": r["id"],
                        "set": r["set"],
                        "scorer": name,
                        "score": got.score,
                        "error": got.error,
                        "usage": got.usage,
                        "model": got.model,
                        "ms": round(1000 * seconds),
                    }
                    rows.append(row)
                    if not got.error:
                        costs.append(row_cost(row))
            finally:  # Ctrl-C or a crash: what was paid for is still saved
                if rows:
                    append_jsonl_rows(path, rows)
            if stop:
                raise stop
            say(Progress(len(answers(name, folder)), total, spent(folder).get(provider, 0.0)))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return Progress(len(answers(name, folder)), total, spent(folder).get(provider, 0.0))


def run_free(
    name: str,
    score: Callable[[list[dict]], list[float]],
    sample: Sequence[dict],
    folder: Path = FOLDER,
    limit: int | None = None,
) -> int:
    """Score every prompt without a saved answer in one go, and save. Returns how many were scored."""
    have = answers(name, folder)
    todo = [r for r in wanted(name, sample, limit) if r["id"] not in have]
    if not todo:
        return 0
    t0 = time.perf_counter()
    scores = score(todo)
    ms = 1000 * (time.perf_counter() - t0) / len(todo)
    append_jsonl_rows(
        answers_file(name, folder),
        [
            {
                "id": r["id"],
                "set": r["set"],
                "scorer": name,
                "score": float(s),
                "error": None,
                "usage": {},
                "model": None,
                "ms": round(ms, 2),
            }
            for r, s in zip(todo, scores, strict=True)
        ],
    )
    return len(todo)


def free_scorer(name: str, model_dir: str | None = None) -> Callable[[list[dict]], list[float]]:
    from . import scorers

    if name == "length":
        return lambda rows: scorers.length_scores([r["text"] for r in rows])
    if name == "random":
        return lambda rows: scorers.random_scores([r["id"] for r in rows])
    if name == "tfidf":
        fn = scorers.tfidf_scorer()
        return lambda rows: fn([r["text"] for r in rows])
    if name == "laya":
        fn = scorers.laya_scorer(model_dir)
        return lambda rows: fn([r["text"] for r in rows])
    raise KeyError(name)


def counts(
    names: Iterable[str], sample: Sequence[dict], folder: Path = FOLDER, limit: int | None = None
) -> dict[str, tuple[int, int, float, bool]]:
    """Per scorer: (saved, wanted, estimated dollars for what is left, whether that estimate comes from
    real answers). Once 5 answers are saved (a trial with --limit 5), their mean cost is used."""
    out = {}
    for name in names:
        have = answers(name, folder)
        rows = wanted(name, sample, limit)
        left = [r for r in rows if r["id"] not in have]
        seen = [row_cost(r) for r in have.values() if not r.get("error")]
        measured = INFO[name].provider != FREE and len(seen) >= 5
        dollars = (
            len(left) * sum(seen) / len(seen) if measured else sum(estimate(name, r["text"]) for r in left)
        )
        out[name] = (len(rows) - len(left), len(rows), dollars, measured)
    return out
