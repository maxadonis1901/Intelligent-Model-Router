"""Is each judge ready for the full run? (`./test_labeling.sh`)

Per judge: one short prompt through the normal API, read with the judge prompt's own parser, then one
look at the provider's batch list. That covers the key, the account's access, the model, the reply
format, the credit and the network. It costs well under a cent and is not counted against the caps.
Nothing is written: no run folder, no label.
"""

from __future__ import annotations

from collections.abc import Mapping

from .costs import reply_cost
from .failures import STOPS, explain
from .judge import Judge
from .parse import ParseError, parse_label
from .run import NAMES

PROMPT = "Fix the typo in the README heading: 'Instalation' should be 'Installation'."


def check(judge: Judge) -> dict:
    """One judge: OK with what it answered, or the reason it is not ready and that stop's exit code."""
    out = {"judge": judge.name, "model": judge.model, "version": judge.version}
    try:
        reply = judge.label_one("ping", PROMPT)
        if reply.error:
            return out | {"ok": False, "code": 1, "detail": f"the request was refused: {reply.error}"}
        try:
            label = parse_label(reply.text, judge.version)
        except ParseError as e:
            return out | {
                "ok": False,
                "code": 1,
                "detail": f"the reply could not be read ({e}): {reply.text!r}",
            }
        judge.can_batch()  # one batch listed, none created
    except STOPS as e:
        code, message = explain(e, "./start_labeling.sh")
        return out | {"ok": False, "code": code, "detail": message.splitlines()[0]}
    try:
        cost = f", ${reply_cost(reply.usage, judge.model, batch=False):.4f}"
    except KeyError:  # a fake judge's model has no price
        cost = ""
    return out | {"ok": True, "code": 0, "detail": f"answered {label.line()}{cost}; batch API reachable"}


def ping(judges: Mapping[str, Judge]) -> list[dict]:
    """Every judge is checked, even after one fails, so one run shows everything there is to fix."""
    return [check(judge) for judge in judges.values()]


def lines(results: list[dict]) -> list[str]:
    """One line per judge for a person to read."""
    return [
        f"{'OK  ' if r['ok'] else 'FAIL'} {NAMES.get(r['judge'], r['judge']):7} {r['model']} "
        f"(judge prompt {r['version']}): {r['detail']}"
        for r in results
    ]
