"""`imr gemini`: which Gemini model each of your levels means, and where those requests go on to.

    imr gemini                                          the model of each level, and the address for tools
    imr gemini models opus=gemini-4-carbon              another model for a level
    imr gemini upstream https://gateway.example.com     requests go on through your own gateway

Antigravity uses these: imr antigravity. Any other tool that speaks the Gemini API and lets you change its
address can too: give it the base URL and ask for the model `imr`.
"""

from __future__ import annotations

import argparse

from intelligent_model_router.cli import sides

SIDE = sides.Side(
    name="gemini",
    style="Gemini",
    effort_key="thinking_level",
    effort_words="thinking level",
    path="",
    starts="imr antigravity or imr proxy start",
    upstream_example="https://generativelanguage.googleapis.com",
    gateway_example="Any gateway that speaks the Gemini API on Google's own paths (/v1beta/models/...). "
    "Give its address without the version path, then name its models with imr gemini models.",
)


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "gemini",
        help="the Gemini model of each level, for Antigravity and other Gemini tools",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sides.register(p.add_subparsers(dest="action", metavar="ACTION"), SIDE)
    p.set_defaults(run=sides.show, side=SIDE, json=False)


__all__ = ["SIDE", "register"]
