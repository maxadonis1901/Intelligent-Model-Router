"""The ways a paid command stops cleanly: one exit code and one plain message for each.

Nothing is lost in any of them. Every reply received is saved before the command exits, and the same
command asks only what is still open. Ctrl-C is one of them too (INTERRUPTED).
"""

from __future__ import annotations

from .judge import AccessRefused, OutOfCredits, TransientError

STOPS = (TransientError, OutOfCredits, AccessRefused)
ACCESS_REFUSED = 12  # after the bake-off's 10 and 11, so one code means one thing everywhere
INTERRUPTED = 130  # Ctrl-C, the code a shell gives it


def interrupted(rerun: str = "./start_labeling.sh") -> str:
    """What Ctrl-C prints instead of a traceback."""
    return (
        "Stopped by you (Ctrl-C). Every answer received is saved. "
        f"Run {rerun} again to continue: it asks only what is still open and sends nothing twice."
    )


def explain(error: Exception, rerun: str = "./start_labeling.sh") -> tuple[int, str]:
    """The exit code and the message for one of STOPS. `rerun` is the script the owner runs again."""
    if isinstance(error, TransientError):
        return 4, (
            f"A provider could not be reached for about an hour ({error}). Everything so far is saved. "
            f"Check the internet connection, then run {rerun} again."
        )
    if isinstance(error, OutOfCredits):
        return 6, (
            f"Out of credits at {error.provider}. Everything so far is saved. Top up and run {rerun} again."
        )
    if isinstance(error, AccessRefused):
        return ACCESS_REFUSED, (
            f"{error.provider} refused {error.detail}; model {error.model}.\n"
            f"Everything so far is saved. Check {error.key} in .env and the account's access on the "
            f"provider's site, then run ./test_labeling.sh and {rerun} again."
        )
    raise TypeError(f"not a clean stop: {error!r}")
