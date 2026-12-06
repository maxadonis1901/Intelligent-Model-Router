"""The ways a paid command stops cleanly: one exit code and one plain message for each.

Nothing is lost in any of them. What was sent and received is on disk, and the same command picks it
up again. Ctrl-C is one of them too (INTERRUPTED): batches already sent keep running at the provider
and are collected, never sent again, on the next run.
"""

from __future__ import annotations

from .judge import AccessRefused, AmbiguousBatch, OutOfCredits, TransientError
from .pipeline import BatchesRejected
from .run import NAMES

STOPS = (TransientError, OutOfCredits, BatchesRejected, AmbiguousBatch, AccessRefused)
ACCESS_REFUSED = 12  # after the bake-off's 10 and 11, so one code means one thing everywhere
INTERRUPTED = 130  # Ctrl-C, the code a shell gives it


def interrupted(rerun: str = "./start_labeling.sh") -> str:
    """What Ctrl-C prints instead of a traceback."""
    return (
        "Stopped by you (Ctrl-C). Everything so far is saved, and batches already sent keep running "
        f"at the providers. Run {rerun} again to continue: it collects them and sends nothing twice."
    )


def explain(error: Exception, rerun: str = "./start_labeling.sh") -> tuple[int, str]:
    """The exit code and the message for one of STOPS. `rerun` is the script the owner runs again."""
    if isinstance(error, TransientError):
        return 4, (
            f"A provider could not be reached ({error}). Everything so far is saved. Check the internet "
            f"connection, then run {rerun} again."
        )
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
    if isinstance(error, AccessRefused):
        return ACCESS_REFUSED, (
            f"{error.provider} refused {error.detail}; model {error.model}.\n"
            f"Nothing was sent. Check {error.key} in .env and the account's access on the provider's "
            f"site, then run ./test_labeling.sh and {rerun} again."
        )
    if isinstance(error, AmbiguousBatch):
        return 5, f"Needs a person: {error}"
    raise TypeError(f"not a clean stop: {error!r}")
