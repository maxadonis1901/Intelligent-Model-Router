"""`python -m intelligent_model_router.proxy`: run the proxy in this terminal until Ctrl+C."""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from intelligent_model_router.proxy import ProxyError, build, warm_up


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m intelligent_model_router.proxy",
        description="Run the local proxy. Then start Claude Code with ANTHROPIC_BASE_URL set to its address.",
    )
    parser.add_argument("--port", type=int, help="the port on 127.0.0.1 (default: proxy.port, 4747)")
    parser.add_argument("--upstream", help="where requests go on to (default: https://api.anthropic.com)")
    parser.add_argument("--no-warm-up", action="store_true", help="load the model at the first prompt")
    parser.add_argument("-v", "--verbose", action="store_true", help="say what each prompt was routed to")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="imr: %(message)s")
    # PyTorch warns at import that "redirects are not supported" on macOS. It is about a tool the proxy
    # never uses and would only puzzle people.
    logging.getLogger("torch.distributed.elastic.multiprocessing.redirects").setLevel(logging.ERROR)
    try:
        server = build(port=args.port, upstream=args.upstream)
    except ProxyError as err:
        print(f"imr: {err}", file=sys.stderr)
        return 1
    if not args.no_warm_up:
        warm_up(server)
    signal.signal(signal.SIGTERM, _stop)
    print(f"imr proxy on {server.url}, sending on to {server.proxy.target}")
    print(f"Start Claude Code with:  ANTHROPIC_BASE_URL={server.url} claude")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _stop(*_: object) -> None:
    raise KeyboardInterrupt


if __name__ == "__main__":
    sys.exit(main())
