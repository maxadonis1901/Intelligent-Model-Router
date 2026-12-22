"""`python -m intelligent_model_router.proxy`: run the proxy in this terminal until Ctrl+C."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import sys
from typing import NoReturn

from intelligent_model_router.proxy import ProxyError, build, openai_base_url, warm_up


def set_up_logging(*, verbose: bool) -> None:
    """Warnings from everything; with `verbose`, also imr's own notes (where each prompt went). Other
    libraries' notes stay out: Hugging Face's HTTP client, for one, logs every request it makes."""
    logging.basicConfig(level=logging.WARNING, format="imr: %(message)s")
    logging.getLogger("intelligent_model_router").setLevel(logging.INFO if verbose else logging.WARNING)
    # PyTorch warns at import that "redirects are not supported" on macOS. It is about a tool the proxy
    # never uses and would only puzzle people.
    logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").setLevel(logging.ERROR)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m intelligent_model_router.proxy",
        description="Run the local proxy. Then start Claude Code with ANTHROPIC_BASE_URL set to its address.",
    )
    parser.add_argument("--port", type=int, help="the port on 127.0.0.1 (default: proxy.port, 4747)")
    parser.add_argument("--upstream", help="where requests go on to (default: https://api.anthropic.com)")
    parser.add_argument(
        "--openai-upstream",
        help="where OpenAI-style requests go on to (default: proxy.openai.upstream, https://api.openai.com/v1)",
    )
    parser.add_argument(
        "--gemini-upstream",
        help="where Gemini-style requests go on to (default: proxy.gemini.upstream, "
        "https://generativelanguage.googleapis.com)",
    )
    parser.add_argument("--no-warm-up", action="store_true", help="load the model at the first prompt")
    parser.add_argument("-v", "--verbose", action="store_true", help="say what each prompt was routed to")
    args = parser.parse_args(argv)

    set_up_logging(verbose=args.verbose)
    try:
        server = build(
            port=args.port,
            upstream=args.upstream,
            openai_upstream=args.openai_upstream,
            gemini_upstream=args.gemini_upstream,
        )
    except ProxyError as err:
        print(f"imr: {err}", file=sys.stderr)
        return 1
    if not args.no_warm_up:
        warm_up(server)
    for name in (signal.SIGTERM, signal.SIGINT):  # `imr proxy stop`, and Ctrl+C here
        signal.signal(name, lambda *_: server.stop_soon())
    print(f"imr proxy on {server.url}, sending on to {server.proxy.target}")
    print(f"Start Claude Code with:  ANTHROPIC_BASE_URL={server.url} claude")
    print("Codex:                   imr codex")
    print("Antigravity:             imr antigravity")
    print(f"OpenAI-style tools:      OPENAI_BASE_URL={openai_base_url(server.url)}  and the model imr")
    try:
        server.serve_forever()
    finally:
        server.server_close()
    return 0


def leave(code: int) -> NoReturn:
    """End this process now. A plain exit waits for every worker thread, and while the model is being
    downloaded those run until the last of its 800 MB is here."""
    logging.shutdown()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


if __name__ == "__main__":
    leave(main())
