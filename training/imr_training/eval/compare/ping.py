"""Is every scorer ready for the comparison? (`./test_comparison.sh`)

Each paid scorer gets two prompts through its normal API, one easy and one hard, read the same way the
full run reads them. That covers the key, the account's access, the model, the reply format, the
credit and the network, and shows the scorer can tell the two apart. laya scores the same two on this
computer. Costs a few cents in all; nothing is saved, so the full run still asks everything.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from ...labelling.costs import reply_cost
from ...labelling.failures import explain
from ...labelling.judge import AccessRefused, OutOfCredits, TransientError
from .scorers import FREE, INFO, PROVIDER_NAMES, Scored

EASY = "rename the variable usr to user in auth.py"
HARD = (
    "Design a payment ledger replicated across three regions that stays correct through a full "
    "region outage: no lost and no doubled charges. Choose the consensus protocol, show how a "
    "transfer commits, and explain what happens to transfers in flight when the leader's region fails."
)
RERUN = "./test_comparison.sh"


def _cost(name: str, got: Sequence[Scored]) -> float:
    model = INFO[name].model
    if not model:
        return 0.0
    try:
        return sum(reply_cost(g.usage, model) for g in got)
    except KeyError:  # a fake scorer's model has no price
        return 0.0


def check(name: str, score_one: Callable[[str], Scored]) -> dict:
    """One scorer: OK when both prompts get a score and the hard one scores higher; WARN when both get
    a score but in the wrong order (it works, but say so); FAIL with the reason and its exit code."""
    out = {"scorer": name, "title": INFO[name].title}
    try:
        easy, hard = score_one(EASY), score_one(HARD)
    except AccessRefused as e:
        return out | {"ok": False, "code": 12, "detail": f"{e.provider} refused {e.detail}; check {e.key}"}
    except (TransientError, OutOfCredits) as e:
        code, message = explain(e, RERUN)
        return out | {"ok": False, "code": code, "detail": message.splitlines()[0]}
    for got in (easy, hard):
        if got.score is None:
            return out | {"ok": False, "code": 1, "detail": f"no score: {got.error}"}
    model = hard.model or easy.model or INFO[name].model or "on this computer"
    detail = f"easy {easy.score:.2f}, hard {hard.score:.2f}, {model}"
    if INFO[name].provider != FREE:
        detail += f", ${_cost(name, (easy, hard)):.4f}"
    if hard.score <= easy.score:
        return out | {"ok": True, "warn": True, "code": 0, "detail": detail + " (hard did not score higher)"}
    return out | {"ok": True, "warn": False, "code": 0, "detail": detail}


def ping(scorers: dict[str, Callable[[str], Scored]]) -> list[dict]:
    """Every scorer is checked, even after one fails, so one run shows everything there is to fix."""
    return [check(name, fn) for name, fn in scorers.items()]


def lines(results: list[dict]) -> list[str]:
    out = []
    for r in results:
        tag = "FAIL" if not r["ok"] else "WARN" if r.get("warn") else "OK  "
        provider = PROVIDER_NAMES.get(INFO[r["scorer"]].provider, "local")
        out.append(f"{tag} {r['scorer']:<13} {provider:<9} {r['detail']}")
    return out
