"""When a model's answer means "try the next one", and for how long to keep away from it.

Checked in Phase 0 (docs/DECISIONS.md): a fallback is possible only before anything has reached Claude
Code, so the proxy holds a reply's headers until it has the first event. These count:

- **unavailable**: the model is not found (404) or not allowed for this account (403), as when Fable is
  not on the plan. The model is skipped for a while (`proxy.remember_minutes`), then tried again.
- **busy**: overloaded (529, or an `overloaded_error` as the first event) or rate limited (429). The next
  model answers this prompt; the next typed prompt tries the first model again.

A spend cap or an empty credit balance is not a reason: every model would refuse, so the error is passed
on as it is. So is any other error, and any error once the reply has started.
"""

from __future__ import annotations

import json
from typing import Any, Literal

Reason = Literal["unavailable", "busy"]

_UNAVAILABLE_STATUS = {404: "not_found_error", 403: "permission_error"}
_MONEY_WORDS = ("spend", "credit", "billing", "balance")


def reason_for(status: int, body: bytes | Any) -> Reason | None:
    """Why `status` and the error `body` (bytes or parsed) mean the next model should answer, or None."""
    error = _error(body)
    kind = str(error.get("type") or "")
    message = str(error.get("message") or "").lower()
    if status in _UNAVAILABLE_STATUS:
        return "unavailable" if kind in ("", _UNAVAILABLE_STATUS[status]) else None
    if status == 529 or (status == 200 and kind == "overloaded_error"):
        return "busy"
    if status == 429 or (status == 200 and kind == "rate_limit_error"):
        return None if any(word in message for word in _MONEY_WORDS) else "busy"
    if status >= 500 and kind == "overloaded_error":
        return "busy"
    return None


def describe(model: str, reason: Reason) -> str:
    """How the status line and the reason say it: 'fable unavailable', 'fable busy'."""
    return f"{model} {'unavailable' if reason == 'unavailable' else 'busy'}"


def _error(body: bytes | Any) -> dict:
    if isinstance(body, bytes | bytearray):
        try:
            body = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return {}
    if isinstance(body, dict):
        inner = body.get("error")
        return inner if isinstance(inner, dict) else {}
    return {}


__all__ = ["Reason", "describe", "reason_for"]
