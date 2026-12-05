"""The bake-off report: GO or NO-GO first, then every number behind it.

Two files come out of the same findings:

    the page      Markdown for a person (docs/BAKEOFF-REPORT.md)
    the numbers   JSON for the scripts (artifacts/bakeoff/report.json); `winner` and `lock` read it

The exam questions and the issues are other people's text, so none of it is copied into the page.
The examples a person reads are our own prompts.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import TypeVar

from ...bars import BANDS, band_chart
from ...shared import PROJECT_FILE, band_for
from ..flatten import flatten
from ..prompt import lock_version
from ..run import NAMES
from ..smoke import MAX_BAND_SHARE
from ..store import write_json_atomic, write_text_atomic
from .findings import SIDES, Findings, Reading
from .rule import LENGTH, MAX_PARSE_FAILURES, MAX_TIES, MIN_AGREEMENT, Verdict
from .runs import RERUN, Arena
from .sample import EXAMS, ISSUES, OURS, counts
from .stats import INTERVAL, MIN_GAP, RESAMPLES, Check, Gap, flat_scores, raw_scores

EXAMPLES_PER_BAND = 3
EXAMPLE_CHARS = 110

Item = TypeVar("Item")


class NoReport(RuntimeError):
    """The bake-off has not written its report yet."""


class NoLock(RuntimeError):
    """This bake-off must not choose the judge prompt."""


# ------------------------------------------------------------------ small pieces of text


def _judge(name: str) -> str:
    return NAMES.get(name, name)


def _scorer(name: str) -> str:
    return "prompt length alone" if name == LENGTH else name


def _sentence_case(text: str) -> str:
    return text[:1].upper() + text[1:]


def _signed(value: float) -> str:
    """'+0.07' or '-0.07', and a plain '0.00' for what rounds to nothing."""
    text = f"{value:+.2f}"
    return "0.00" if text in ("+0.00", "-0.00") else text


def _table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines)


def _chart(scores: Iterable[float]) -> str:
    return f"```\n{band_chart(scores)}\n```"


def _one_line(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= EXAMPLE_CHARS else line[: EXAMPLE_CHARS - 1] + "…"


def _evenly(items: Sequence[Item], n: int) -> list[Item]:
    """n of `items`, spread from the first to the last; all of them when there are no more than n."""
    if len(items) <= n:
        return list(items)
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


# ------------------------------------------------------------------ the page


def headline(verdict: Verdict) -> str:
    if verdict.go:
        return f"**GO: label the dataset with judge prompt {verdict.winner}.**"
    return "**NO-GO: do not start labelling.**"


def opening(found: Findings) -> str:
    """The top of the page: the verdict, how it was reached, and what was tried."""
    size = counts(found.sample)
    judge_a, judge_b = (_judge(name) for name in found.judges)
    cost = sum(reading.stats.usd for reading in found.readings.values())
    parts = ["# Bake-off report", headline(found.verdict)]
    if found.fake:
        parts.append(
            "> Made with fake judges, to test the code. It says nothing about the real judges, "
            "and it locks nothing."
        )
    parts.append(" ".join(found.verdict.notes))
    if not found.verdict.go:
        parts.append(
            "Nothing more is spent: `./start_labeling.sh` refuses to run until a judge prompt is locked."
        )
    parts.append(
        f"Tried on {size['prompts']} prompts: {size[OURS]} of our own, {size[EXAMS]} exam questions and "
        f"{size[ISSUES]} GitHub issues, with {size['asked_twice']} of them asked twice. "
        f"Judge A is {judge_a}, judge B is {judge_b}. The runs cost ${cost:.2f}."
    )
    return "\n\n".join(parts)


def _versions(found: Findings) -> str:
    def row(what: str, value, limit: str = "") -> list[str]:
        return [what, *(value(reading) for reading in found.readings.values()), limit]

    def against_itself(name: str):
        return lambda reading: f"{reading.repeatability[name]:.2f}"

    rows = [
        row(
            "First replies that could not be read",
            lambda r: f"{r.stats.parse_failures:.1%}",
            f"at most {MAX_PARSE_FAILURES:.0%}",
        ),
        row(
            "A judge's raw scores in its fullest band",
            lambda r: f"{r.stats.top_band:.0%}",
            f"at most {MAX_BAND_SHARE:.0%}",
        ),
        row("Prompts on one exact final score", lambda r: f"{r.stats.ties:.1%}", f"at most {MAX_TIES:.0%}"),
        row(
            "How alike the two judges order the prompts",
            lambda r: f"{r.stats.agreement:.2f}",
            f"at least {MIN_AGREEMENT:.2f}",
        ),
        row("The same, over the whole sample", lambda r: f"{r.agreement_all_prompts:.2f}"),
        *(row(f"{_judge(name)} against itself, asked twice", against_itself(name)) for name in found.judges),
        row("Prompts left without two usable labels", lambda r: str(r.unlabelled)),
        row("Cost", lambda r: f"${r.stats.usd:.2f}"),
    ]
    lines = [
        "## The versions side by side",
        "The first four rows are read on our own prompts, and a version that breaks a limit is dropped. "
        "Order is compared by rank correlation: 1 is the same order, 0 is no relation.",
        _table(["", *found.readings, "Limit"], rows),
    ]
    if found.verdict.dropped:
        dropped = [f"- {version}: {'; '.join(why)}" for version, why in found.verdict.dropped.items()]
        lines += ["Dropped:", "\n".join(dropped)]
    return "\n\n".join(lines)


def _winning_gaps(gaps: Iterable[Gap]) -> list[Gap]:
    """Each pair of scorers once per check, the better one first."""
    return [gap for gap in gaps if gap.gap > 0 or (gap.gap == 0 and gap.a < gap.b)]


def _difficulty(found: Findings) -> str:
    title = "## Does the order match real difficulty?"
    if not found.checks:
        return f"{title}\n\nNo version passed the limits above, so none was compared with real difficulty."
    scorers = list(found.checks[0].scores)
    names = [_scorer(scorer) for scorer in scorers]

    def values(check: Check) -> list[str]:
        return [f"{check.value(scorer):.2f}" for scorer in scorers]

    overall = [[f"{_sentence_case(check.name)} ({check.size()})", *values(check)] for check in found.checks]
    lines = [
        title,
        "Rank correlation between each scorer's order and the real one. Exam questions are ordered by "
        "how many of 112 open models got them wrong, inside each benchmark, and the figure is the "
        "middle one of the benchmarks. GitHub issues are ordered by people's rating of the time a fix "
        "takes. A version has to beat prompt length alone, which costs nothing to compute.",
        _table(["", *names], overall),
    ]
    for check in found.checks:
        if len(check.difficulty) > 1:
            result = {scorer: check.by_group(scorer) for scorer in scorers}
            per_group = [
                [f"{group} ({len(known)})", *(f"{result[scorer][group]:.2f}" for scorer in scorers)]
                for group, known in check.difficulty.items()
            ]
            lines += [f"{_sentence_case(check.name)}, group by group:", _table(["", *names], per_group)]
    low, high = INTERVAL
    lines += [
        f"Is a gap real? The prompts were resampled {RESAMPLES:,} times. A gap is clear when the middle "
        f"{high - low:.0f}% of the resampled differences stay above zero and the gap is at least {MIN_GAP}.",
        _table(
            ["Check", "Better", "Than", "Gap", "Interval", "Clear"],
            [
                [
                    _sentence_case(gap.check),
                    _scorer(gap.a),
                    _scorer(gap.b),
                    _signed(gap.gap),
                    f"{_signed(gap.low)} to {_signed(gap.high)}",
                    "yes" if gap.clear else "no",
                ]
                for gap in _winning_gaps(found.gaps)
            ],
        ),
    ]
    return "\n\n".join(lines)


def _spread(found: Findings) -> str:
    lines = [
        "## How the scores spread",
        "On our own prompts. A judge's raw scores may bunch up. The final score is a prompt's place in "
        "the order, so after flattening every band holds a fifth unless prompts tie.",
    ]
    for version, reading in found.readings.items():
        lines.append(f"### {version}")
        for name, side in zip(found.judges, SIDES, strict=True):
            lines += [f"{_judge(name)}, raw scores:", _chart(raw_scores(reading.ours, side))]
        lines += ["Final score, after flattening:", _chart(flat_scores(reading.ours))]
    return "\n\n".join(lines)


def _examples(sample: Iterable[dict], winner: str, reading: Reading) -> str:
    text = {row["id"]: row["text"] for row in sample}
    in_band: dict[str, list[tuple[float, str]]] = {band: [] for band in BANDS}
    for pid, place in flatten(reading.ours).items():
        in_band[band_for(place.complexity)].append((place.complexity, pid))
    listing = []
    for band, scored in in_band.items():
        chosen = _evenly(sorted(scored), EXAMPLES_PER_BAND)
        listing += [band, *(f"  {score:.2f}  {_one_line(text[pid])}" for score, pid in chosen)]
    return "\n\n".join(
        [
            "## What the winner calls easy and hard",
            f"Our own prompts with the score {winner} gives them, up to {EXAMPLES_PER_BAND} from each band. "
            "Worth reading: does the order look right to you?",
            "```\n" + "\n".join(listing) + "\n```",
        ]
    )


def page(found: Findings) -> str:
    """The whole report as Markdown."""
    sections = [opening(found), _versions(found), _difficulty(found), _spread(found)]
    if found.verdict.go:
        winner = found.verdict.winner
        sections.append(_examples(found.sample, winner, found.readings[winner]))
    return "\n\n".join(sections)


# ------------------------------------------------------------------ the numbers file


def summary(found: Findings) -> dict:
    """Everything on the page as plain numbers, for the scripts and for later comparison."""
    return {
        "fake": found.fake,
        "go": found.verdict.go,
        "winner": found.verdict.winner,
        "notes": found.verdict.notes,
        "dropped": found.verdict.dropped,
        "judges": found.judges,
        "sample": counts(found.sample),
        "versions": {
            version: {
                **asdict(reading.stats),
                "agreement_all_prompts": reading.agreement_all_prompts,
                "repeatability": reading.repeatability,
                "unlabelled": reading.unlabelled,
            }
            for version, reading in found.readings.items()
        },
        "checks": {
            check.name: {
                "prompts": check.size(),
                "scorers": {
                    scorer: {"value": check.value(scorer), "by_group": check.by_group(scorer)}
                    for scorer in check.scores
                },
            }
            for check in found.checks
        },
        "gaps": [{**asdict(gap), "clear": gap.clear} for gap in found.gaps],
    }


def write(arena: Arena, found: Findings) -> None:
    write_text_atomic(arena.report_page, page(found) + "\n")
    write_json_atomic(arena.report_file, summary(found))


def read_summary(arena: Arena) -> dict:
    if not arena.report_file.exists():
        raise NoReport(f"there is no bake-off report yet. Run {RERUN} first.")
    return json.loads(arena.report_file.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ locking the winner


def lock_winner(arena: Arena, project_file: Path = PROJECT_FILE) -> str:
    """Write a real bake-off's winner into project.json and return it.

    NoLock for a fake bake-off, wherever its report sits, and for a NO-GO: neither may choose the
    prompt the paid labelling run uses.
    """
    numbers = read_summary(arena)
    if arena.fake or numbers.get("fake") is not False:
        raise NoLock("this bake-off used fake judges; only a real one chooses the judge prompt")
    if not (numbers.get("go") and numbers.get("winner")):
        raise NoLock("the bake-off ended in NO-GO, so no judge prompt is locked")
    lock_version(numbers["winner"], project_file)
    return numbers["winner"]
