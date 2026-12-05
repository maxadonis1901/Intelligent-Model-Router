"""The ways a paid command stops cleanly: one exit code and one plain message for each.

Nothing is lost in any of them. What was sent and received is on disk, and the same command picks it
up again.
"""

from __future__ import annotations

from .costs import BudgetExceeded
from .judge import AmbiguousBatch, OutOfCredits, TransientError
from .pipeline import BatchesRejected
from .run import NAMES

STOPS = (BudgetExceeded, TransientError, OutOfCredits, BatchesRejected, AmbiguousBatch)


def explain(error: Exception, rerun: str = "./start_labeling.sh") -> tuple[int, str]:
    """The exit code and the message for one of STOPS. `rerun` is the script the owner runs again."""
    if isinstance(error, BudgetExceeded):
        return 3, (
            f"Stopped by the spend cap: {error}\n"
            f"Nothing was lost. Raise that cap in .env only if you mean to, then run {rerun} again."
        )
    if isinstance(error, TransientError):
        return 4, f"Provider unavailable ({error}). Everything so far is saved; rerun the same command later."
    if isinstance(error, OutOfCredits):
        return 6, (
            f"Out of credits at {error.provider}. Everything so far is saved. Top up and run {rerun} again."
        )
    if isinstance(error, BatchesRejected):
        return 7, (
            f"{NAMES.get(error.judge, error.judge)} rejected two batches in a row: {error.reason}\n"
            "Nothing was lost; those prompts go out again on the next run. Wait (for a queue limit, "
            f"until earlier batches finish) and run {rerun} again."
        )
    if isinstance(error, AmbiguousBatch):
        return 5, f"Needs a person: {error}"
    raise TypeError(f"not a clean stop: {error!r}")
