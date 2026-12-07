"""`imr settings`: the settings page, in your browser.

It edits your settings file, or this project's, and shows what each change does before it is saved: the
line that splits prompts between models, where sample prompts land, what a mix of prompts would cost, and
where any prompt you type would go. Nothing is written until you select Save.

The page is served on 127.0.0.1 at an address with a random part, made for this run only. It stops when
you close it from the page, or with Ctrl+C here.

The browser is not handed that address: it opens a small file that only you can read, which leads to the
page. An address passed to a program can be read by other people signed in to the same machine.
"""

from __future__ import annotations

import argparse
import html
import os
import shutil
import signal
import tempfile
import threading
import webbrowser
from pathlib import Path

from intelligent_model_router.cli.base import PROXY, CliError, Ctx


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "settings",
        help="change your settings on a page in the browser, seeing what each change does",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--project", action="store_true", help="start on this project's settings, not yours")
    p.add_argument("--port", type=int, default=0, help="the port on 127.0.0.1 (default: any free port)")
    p.add_argument("--no-open", action="store_true", help="print the address; don't open a browser")
    p.set_defaults(run=settings_page)


def settings_page(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import ConfigError, load_config
    from intelligent_model_router.router import Router
    from intelligent_model_router.ui.app import Settings
    from intelligent_model_router.ui.server import Server

    # The page is where broken settings get fixed, so it opens even when they don't load; the model is
    # then found from the defaults (a model_source of your own is used whenever your settings load).
    try:
        config = ctx.config()
    except ConfigError:
        config = load_config(use_files=False, env={})
        ctx.warn("your settings have problems; the page lists them so you can fix them")
    router = Router(config=config, cwd=ctx.cwd, env=ctx.env, log=False)
    try:
        server = Server(Settings(ctx.cwd, ctx.env, router), port=args.port)
    except OSError as err:
        raise CliError(
            f"cannot listen on 127.0.0.1:{args.port}: {err.strerror or err}",
            PROXY,
            hint="choose another port with --port, or leave it out to use any free one",
        ) from None
    url = server.url + ("?scope=project" if args.project else "")

    threading.Thread(target=_load_model, args=(ctx, config, router), daemon=True).start()
    s = ctx.style
    ctx.say(f"Settings page: {s.accent(url)}")
    ctx.say(s.dim("Close it from the page, or press Ctrl+C here."))
    ctx.out.flush()
    folder = Path(tempfile.mkdtemp(prefix="imr-settings-"))  # only you can open it (0700)

    # SIGTERM stops the page like Ctrl+C. Signal handlers can only be set from the main thread.
    on_main = threading.current_thread() is threading.main_thread()
    previous = signal.signal(signal.SIGTERM, _stop) if on_main else None
    try:
        if not args.no_open and not _open(url, folder):
            ctx.note("Could not open a browser here; open the address above in one.")
        server.serve_forever()
    except KeyboardInterrupt:
        ctx.note("")
    finally:
        if on_main:
            signal.signal(signal.SIGTERM, previous)
        server.server_close()
        router.unload()
        shutil.rmtree(folder, ignore_errors=True)
    if server.stopped.is_set():
        ctx.say("Settings page closed.")
    return 0


def _load_model(ctx: Ctx, config, router) -> None:
    """Load the model while the page opens (downloading it first if needed); the page waits for it."""
    from intelligent_model_router.cli.scoring import ensure_model
    from intelligent_model_router.engine import ModelError

    try:
        ensure_model(ctx, config)
        router.warm_up()
    except ModelError as err:
        ctx.warn(f"the model could not be loaded ({err}); the page works, without sample prompts")
    except Exception as err:  # noqa: BLE001 - the page still works without the model
        ctx.warn(f"the model could not be loaded: {type(err).__name__}: {err}")


def _open(url: str, folder: Path) -> bool:
    """Open the page through a file in `folder`, so the token is never in a program's arguments."""
    try:
        return webbrowser.open(launch_file(url, folder).as_uri(), new=2)
    except (webbrowser.Error, OSError):
        return False


def launch_file(url: str, folder: Path) -> Path:
    """An HTML file, readable by you only, that takes the browser on to `url`."""
    path = folder / "open-settings.html"
    href = html.escape(url, quote=True)
    page = (
        '<!doctype html>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="refresh" content="0;url={href}">\n'
        "<title>Opening the settings page</title>\n"
        f'<p><a href="{href}">Open the settings page</a></p>\n'
    )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(page)
    return path


def _stop(*_: object) -> None:
    raise KeyboardInterrupt
