"""The 600 short, context-dependent agent prompts (docs/SPEC.md, Step 1, "The last 600").

Hand-written phrasings, grouped by what they usually ask for. The group gives the type and level
hints (hints only; the judges label them). Variation is light: casing, punctuation, a politeness word
or a short context tail. Every variant keeps its phrasing id as `group`, so the split never puts
variants of one phrasing in different splits. Nothing here comes from anyone's session history.
"""

from __future__ import annotations

import random

from .dedupe import exact_key
from .record import Record

SOURCE = "imr-short-agent"
LICENCE = "MIT (written for this project)"

# group name -> (type_hint, level_hint, phrasings)
GROUPS: dict[str, tuple[str, str, list[str]]] = {
    "fix": (
        "debugging",
        "L3",
        [
            "fix it",
            "fix this",
            "why is this failing",
            "why is this broken",
            "it's still broken",
            "still not working",
            "that didn't work",
            "same error",
            "now it crashes",
            "it throws an error now",
            "the build is failing",
            "tests are red",
            "make the tests pass",
            "fix the failing test",
            "fix the type errors",
            "fix the lint errors",
            "the app won't start",
            "it hangs forever",
            "this returns undefined",
            "why is this null",
            "getting a 500 now",
            "it works locally but not in CI",
            "find the bug",
            "debug this",
            "what's causing this error",
            "fix the flaky test",
            "it's off by one somewhere",
            "the page is blank",
            "memory keeps growing",
            "it's way slower than before",
        ],
    ),
    "go_on": (
        "agent_tool_use",
        "L2",
        [
            "continue",
            "keep going",
            "go ahead",
            "do it",
            "yes do that",
            "proceed",
            "carry on",
            "next step",
            "do the next one",
            "finish it",
            "finish the rest",
            "try again",
            "retry",
            "run it",
            "run the tests",
            "run the build",
            "run the linter",
            "commit this",
            "commit and push",
            "open a PR",
            "undo that",
            "revert the last change",
            "go back to the previous version",
            "apply the same change everywhere",
            "do the same for the other files",
            "install the dependencies",
            "update the dependencies",
            "check the logs",
            "search the codebase for this",
            "rename it everywhere",
        ],
    ),
    "explain": (
        "code_explain_review",
        "L2",
        [
            "what does this do",
            "explain this",
            "explain the error",
            "what changed",
            "summarise the diff",
            "review this",
            "review my changes",
            "is this right",
            "does this look ok",
            "any issues with this?",
            "why did you do it that way",
            "walk me through it",
            "what is this file for",
            "where is this used",
            "how does this work",
            "what does this regex match",
            "add comments",
            "document this",
            "write the docstrings",
            "is this safe",
        ],
    ),
    "build": (
        "backend_logic",
        "L3",
        [
            "implement the rest",
            "add error handling",
            "handle the edge cases",
            "add validation",
            "add retries",
            "add logging",
            "add caching",
            "make it async",
            "add pagination",
            "write the tests",
            "add a test for this",
            "add tests for the edge cases",
            "make it faster",
            "optimise this",
            "clean this up",
            "refactor this",
            "simplify this",
            "split this function",
            "remove the duplication",
            "add types",
            "make it configurable",
            "add a flag for it",
            "wire it up",
            "hook it up to the API",
            "add the endpoint",
        ],
    ),
    "plan": (
        "architecture_planning",
        "L4",
        [
            "how should we structure this",
            "plan it out first",
            "what's the best approach here",
            "make a plan",
            "break this into steps",
            "is there a better design",
            "should this be a separate service",
            "how would you refactor the whole module",
            "what are the trade-offs",
            "design the data model",
            "how do we migrate this without downtime",
            "how should this scale",
            "pick an approach and justify it",
            "think about the architecture first",
            "write a design doc for this",
        ],
    ),
    "ops": (
        "devops_shell",
        "L3",
        [
            "deploy it",
            "set up CI",
            "add a Dockerfile",
            "fix the pipeline",
            "why is the container exiting",
            "set up the env vars",
            "add a GitHub action for this",
            "fix the permissions",
            "the port is already in use",
            "clear the cache and rebuild",
            "write a script for this",
            "automate this",
        ],
    ),
    "ui": (
        "frontend_ui",
        "L2",
        [
            "make it look nicer",
            "center this",
            "fix the layout",
            "make it responsive",
            "it looks wrong on mobile",
            "add dark mode",
            "match the design",
            "the button doesn't do anything",
            "add a loading state",
            "make it accessible",
            "fix the spacing",
            "the modal won't close",
        ],
    ),
    "data": (
        "data_sql",
        "L3",
        [
            "speed up this query",
            "write the migration",
            "why does this query return duplicates",
            "add an index",
            "load this into a dataframe",
            "fix the join",
            "write the SQL for it",
            "seed the database",
        ],
    ),
    "words": (
        "writing_editing",
        "L2",
        [
            "make this shorter",
            "reword this",
            "update the README",
            "write the changelog",
            "write a commit message",
            "write the PR description",
            "fix the typos",
            "make it sound more professional",
        ],
    ),
    "chat": (
        "conversation",
        "L1",
        [
            "thanks",
            "ok",
            "looks good",
            "perfect",
            "nice, thanks",
            "hmm",
            "never mind",
            "what do you think?",
            "are you sure?",
            "wait",
        ],
    ),
}

_PREFIXES = ["", "", "", "", "pls ", "please ", "ok ", "now ", "can you ", "just "]
_SUFFIXES = ["", "", "", "", " please", " pls", " now", " again", " for me"]
_TAILS = [
    "",
    "",
    "",
    "",
    "",
    "",
    " in the auth module",
    " on the login page",
    " in utils.py",
    " in the api folder",
    " for the checkout flow",
    " in the worker",
    " in the settings page",
    " in main.ts",
]
_ENDINGS = ["", "", "", ".", "!", "?"]

# chat-like phrasings stay as they are apart from casing and punctuation
_PLAIN_GROUPS = {"chat"}


def all_phrasings() -> list[tuple[str, str, str, str]]:
    """(phrasing_id, text, type_hint, level_hint) for every hand-written phrasing."""
    out = []
    for group, (type_hint, level_hint, phrasings) in GROUPS.items():
        for i, text in enumerate(phrasings):
            out.append((f"{group}-{i:02d}", text, type_hint, level_hint))
    return out


def _vary(text: str, plain: bool, rng: random.Random) -> str:
    if not plain:
        text = rng.choice(_PREFIXES) + text + rng.choice(_TAILS) + rng.choice(_SUFFIXES)
    ending = rng.choice(_ENDINGS)
    if text.endswith("?"):
        ending = ""
    text = text + ending
    roll = rng.random()
    if roll < 0.45:
        text = text[0].upper() + text[1:]
    elif roll < 0.5:
        text = text.upper()
    return text


def generate(n: int, rng: random.Random) -> list[Record]:
    """n distinct prompts: every phrasing at least once, then variants spread evenly."""
    phrasings = all_phrasings()
    if n < len(phrasings):
        raise ValueError(f"need at least one prompt per phrasing ({len(phrasings)})")
    records: list[Record] = []
    seen: set[str] = set()
    counts = {pid: 0 for pid, *_ in phrasings}
    order = list(phrasings)
    i = 0
    attempts = 0
    while len(records) < n:
        if i % len(order) == 0:
            rng.shuffle(order)
        pid, base, type_hint, level_hint = order[i % len(order)]
        i += 1
        group = pid.rsplit("-", 1)[0]
        text = base if counts[pid] == 0 else _vary(base, group in _PLAIN_GROUPS, rng)
        attempts += 1
        if attempts > n * 50:
            raise RuntimeError("could not make enough distinct variants")
        key = exact_key(text)  # the build's exact dedupe key: variants must survive it
        if key in seen:
            continue
        seen.add(key)
        counts[pid] += 1
        records.append(
            Record(
                text=text,
                type_hint=type_hint,
                level_hint=level_hint,
                source=SOURCE,
                source_id=f"{pid}-v{counts[pid]}",
                source_url="",
                licence=LICENCE,
                synthetic=True,
                extra={"group": f"short-{pid}", "republish": "prompts may be republished"},
            )
        )
    return records
