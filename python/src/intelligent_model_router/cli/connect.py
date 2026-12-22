"""`imr connect`: route the Codex and Antigravity apps, and the editors, not only what imr starts itself.

    imr connect codex                  Codex everywhere: the app, the IDE extension and plain `codex`
    imr connect antigravity            Antigravity everywhere: the app and plain `agy`
    imr connect codex --print          only show the lines, to add them yourself
    imr connect codex --remove         undo it

`imr codex` and `imr antigravity` need none of this. Connecting changes the tool's own settings file, so
from then on the tool needs the proxy running: imr proxy start (again after the computer restarts).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli import antigravity, sides
from intelligent_model_router.cli import codex as codex_cli
from intelligent_model_router.cli import gemini as gemini_cli
from intelligent_model_router.cli.base import FAILED, USAGE, CliError, Ctx
from intelligent_model_router.cli.output import table
from intelligent_model_router.proxy.targets import ALIAS

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig

OURS = "  # imr connect"  # ends every line imr adds to config.toml, so --remove takes out those and no others
KEPT = "# imr kept: "  # starts a line of yours that imr set aside, so --remove can put it back
BACKUP = ".before-imr"
KEY_PLACEHOLDER = "YOUR_GEMINI_API_KEY"
RESTART = "Quit and reopen the app, the editor or the session to use it."
NEEDS_PROXY = "It needs the proxy running. After the computer restarts: imr proxy start"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "connect",
        help="route the Codex or Antigravity app too, by changing the tool's own settings",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    tools = p.add_subparsers(dest="tool", metavar="TOOL")
    for name, fn, text in (
        ("codex", connect_codex, "the Codex app, its IDE extension and plain `codex`"),
        ("antigravity", connect_antigravity, "the Antigravity app and plain `agy`"),
    ):
        q = tools.add_parser(name, help=text)
        how = q.add_mutually_exclusive_group()
        how.add_argument("--remove", action="store_true", help="take imr out of the settings again")
        how.add_argument("--print", action="store_true", help="show what to add, change nothing")
        q.add_argument("-y", "--yes", action="store_true", help="do not ask before changing the file")
        q.set_defaults(run=fn)
        if name == "codex":
            q.add_argument(
                "--sign-in",
                choices=(codex_cli.CHATGPT, codex_cli.API_KEY),
                help="how Codex is signed in (default: ask Codex; chatgpt if it is not on PATH)",
            )
    p.set_defaults(run=overview)


def overview(ctx: Ctx, args: argparse.Namespace) -> int:
    rows = []
    for name, url in (("codex", codex_url(ctx.env)), ("antigravity", antigravity_url(ctx.env))):
        rows.append([name, f"connected through {url}" if url else f"not connected: imr connect {name}"])
    ctx.say(table(rows))
    return 0


# ---------------------------------------------------------------------------------- Codex


def codex_path(env: Mapping[str, str]) -> Path:
    return codex_cli.home(env) / "config.toml"


def codex_url(env: Mapping[str, str]) -> str | None:
    """The address Codex's own settings send it to, if that is imr."""
    try:
        data = tomllib.loads(codex_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("model_provider") != codex_cli.PROVIDER:
        return None
    providers = data.get("model_providers")
    ours = providers.get(codex_cli.PROVIDER) if isinstance(providers, dict) else None
    url = ours.get("base_url") if isinstance(ours, dict) else None
    return url if isinstance(url, str) else None


def connect_codex(ctx: Ctx, args: argparse.Namespace) -> int:
    path = codex_path(ctx.env)
    before = _read_text(path)
    if args.remove:
        return _disconnect_codex(ctx, args, path, before)

    sign_in = _codex_sign_in(ctx, args.sign_in)
    config = ctx.config()
    if args.print:
        from intelligent_model_router.cli.proxyctl import _port
        from intelligent_model_router.proxy import chatgpt_base_url

        address = f"http://127.0.0.1:{_port(ctx)}"
        chatgpt = sign_in.kind == codex_cli.CHATGPT
        url = chatgpt_base_url(address) if chatgpt else address + codex_cli.SIDE.path
        top, provider = codex_lines(url, sign_in)
        ctx.note(f"In {path}, above the first [table]:")
        ctx.say("\n".join(top))
        ctx.note("and at the end:")
        ctx.say("\n".join(provider))
        return 0

    url = codex_cli.start(ctx, config, sign_in)
    top, provider = codex_lines(url, sign_in)
    after, kept = with_imr(before, top, provider, path)
    ctx.say(f"{path} gets:")
    for line in (*top, *provider):
        ctx.say(f"  {ctx.style.ok('+')} {line}")
    for line in kept:
        ctx.say(f"  {ctx.style.dim('set aside:')} {line}")
    ctx.say(ctx.style.dim(f"Codex then sends its requests through the proxy, with {sign_in.words}."))
    if not _agreed(ctx, args):
        return FAILED
    _back_up(path, already=OURS in before)
    _write_text(path, after)
    ctx.say(f"Codex is connected. {RESTART}")
    ctx.say(NEEDS_PROXY)
    ctx.note(ctx.estyle.dim("Undo it: imr connect codex --remove"))
    return 0


def _disconnect_codex(ctx: Ctx, args: argparse.Namespace, path: Path, before: str) -> int:
    after = without_imr(before)
    if after == before:
        ctx.say(f"Codex is not connected ({path} has nothing from imr).")
        return 0
    _parse(after, path)
    if not _agreed(ctx, args, f"Take imr out of {path}?"):
        return FAILED
    _write_text(path, after)
    ctx.say(f"Codex talks to OpenAI directly again. {RESTART}")
    return 0


def _codex_sign_in(ctx: Ctx, given: str | None) -> codex_cli.SignIn:
    if given:
        return codex_cli.SignIn(given)
    binary = shutil.which("codex", path=ctx.env.get("PATH"))
    if binary is None:
        ctx.note(
            "The `codex` command is not on PATH, so imr takes it that Codex uses a ChatGPT sign-in. "
            "With an API key: --sign-in api-key"
        )
        return codex_cli.SignIn(codex_cli.CHATGPT)
    sign_in = codex_cli.need_sign_in(ctx, binary)
    if sign_in.variable:
        ctx.warn(
            f"Codex has no sign-in of its own, only {sign_in.variable}. An app you open from the Dock or the "
            "Start menu does not see it; sign in there with: codex login"
        )
    return sign_in


def codex_lines(url: str, sign_in: codex_cli.SignIn) -> tuple[list[str], list[str]]:
    """What config.toml needs: the lines above its first table, and the provider at its end."""
    name = codex_cli.PROVIDER
    top = [f"model = {codex_cli.toml(ALIAS)}{OURS}", f"model_provider = {codex_cli.toml(name)}{OURS}"]
    settings = codex_cli.provider_table(url, sign_in)
    provider = [f"[model_providers.{name}]{OURS}"]
    provider += [f"{key} = {codex_cli.toml(value)}{OURS}" for key, value in settings.items()]
    return top, provider


def with_imr(text: str, top: list[str], provider: list[str], path: Path) -> tuple[str, list[str]]:
    """config.toml with imr's lines in it, and the lines of yours that were set aside for them.

    TOML has no writer in Python's library, so the text is edited and the result read back: every other
    setting must come out as it was, or nothing is written.
    """
    text = without_imr(text)
    data = _parse(text, path)
    if codex_cli.PROVIDER in (data.get("model_providers") or {}):
        raise CliError(
            f"{path} already has a provider named {codex_cli.PROVIDER} that imr did not add",
            USAGE,
            hint="rename or remove it first",
        )
    at = _first_table(text)
    kept: list[str] = []
    head = []
    for line in text[:at].splitlines():
        if re.match(r"\s*(model|model_provider)\s*=", line):
            kept.append(line.strip())
            line = KEPT + line
        head.append(line)
    body = text[at:].rstrip("\n")
    parts = [*top, *head, *([body] if body else []), *provider]
    after = "\n".join(parts) + "\n"

    wanted = {k: v for k, v in data.items() if k not in ("model", "model_provider", "model_providers")}
    try:
        got = tomllib.loads(after)
    except tomllib.TOMLDecodeError:
        got = {}
    others = {k: v for k, v in (got.get("model_providers") or {}).items() if k != codex_cli.PROVIDER}
    same = {k: v for k, v in got.items() if k not in ("model", "model_provider", "model_providers")}
    if same != wanted or others != (data.get("model_providers") or {}) or got.get("model") != ALIAS:
        raise CliError(
            f"imr cannot change {path} safely, so it is left as it is",
            FAILED,
            hint="add the lines yourself: imr connect codex --print",
        )
    return after, kept


def without_imr(text: str) -> str:
    """config.toml without imr's lines, your own put back. Lines Codex added since then stay."""
    lines = text.splitlines(keepends=True)
    if not any(line.rstrip().endswith(OURS.strip()) or line.startswith(KEPT) for line in lines):
        return text
    left = [line for line in lines if not line.rstrip().endswith(OURS.strip())]
    try:
        now = tomllib.loads("".join(left))
    except tomllib.TOMLDecodeError:
        now = {}
    out = []
    for line in left:
        if line.startswith(KEPT):
            line = line[len(KEPT) :]
            if line.split("=", 1)[0].strip() in now:
                continue  # you chose another one since, in Codex itself
        out.append(line)
    return "".join(out)


def _first_table(text: str) -> int:
    """Where the first [table] starts. A line can also start with [ inside a list or a long string; what is
    above such a line is not whole TOML, so it does not count."""
    for found in re.finditer(r"^[ \t]*\[", text, re.MULTILINE):
        try:
            tomllib.loads(text[: found.start()])
        except tomllib.TOMLDecodeError:
            continue
        return found.start()
    return len(text)


def _parse(text: str, path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as err:
        raise CliError(f"{path} is not valid TOML: {err}", FAILED, hint="fix it first") from None


# ---------------------------------------------------------------------------------- Antigravity


def antigravity_url(env: Mapping[str, str]) -> str | None:
    """The address Antigravity's own settings send it to, if that is imr."""
    try:
        data = json.loads(antigravity.settings_path(env).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data["gateway"]["url"] if is_ours(data) else None


def is_ours(data: Any) -> bool:
    gateway = data.get("gateway") if isinstance(data, dict) else None
    models = data.get("models") if isinstance(data, dict) else None
    return (
        isinstance(gateway, dict)
        and antigravity.ours(gateway.get("url"))
        and isinstance(models, dict)
        and models.get("defaultModelId") == ALIAS
    )


def connect_antigravity(ctx: Ctx, args: argparse.Namespace) -> int:
    path = antigravity.settings_path(ctx.env)
    if args.print:
        from intelligent_model_router.cli.proxyctl import _port

        ctx.note(f"In {path}:")
        added = antigravity_settings(ctx.config(), f"http://127.0.0.1:{_port(ctx)}", KEY_PLACEHOLDER)
        ctx.say(json.dumps(added, indent=2))
        return 0
    before = _read_json(path)
    if args.remove:
        return _disconnect_antigravity(ctx, args, path, before)

    config = ctx.config()
    gateway = before.get("gateway") if isinstance(before.get("gateway"), dict) else {}
    now = str(gateway.get("url") or "").rstrip("/")
    if now and not antigravity.ours(now) and now != gemini_cli.SIDE.upstream(config):
        raise CliError(
            f"Antigravity already uses the gateway {now}",
            USAGE,
            hint=f"to keep it, behind imr: imr gemini upstream {now}, then this again",
        )
    key = _gemini_key(ctx, gateway)
    live = sides.start(ctx, config, gemini_cli.SIDE)
    added = antigravity_settings(config, live.url, key)
    shown = antigravity_settings(config, live.url, f"…{key[-4:]}" if len(key) > 12 else "…")
    ctx.say(f"{path} gets:")
    for line in json.dumps(shown, indent=2, ensure_ascii=False).splitlines():
        ctx.say(f"  {ctx.style.ok('+')} {line}")
    ctx.say(
        ctx.style.dim(
            "Your Gemini API key is stored in that file, readable by you only. Antigravity then bills by use "
            "through the key, not through a Google plan."
        )
    )
    if admin := antigravity.admin_gateway(ctx.env):
        ctx.warn(f"{admin} sets a gateway too, and Antigravity puts that file first")
    if not _agreed(ctx, args):
        return FAILED
    _back_up(path, already=is_ours(before))
    after = dict(before)
    after["gateway"] = gateway | added["gateway"]
    after["models"] = added["models"]
    _write_private(path, after)
    ctx.say(f"Antigravity is connected. {RESTART}")
    ctx.say(NEEDS_PROXY)
    ctx.note(ctx.estyle.dim("Undo it: imr connect antigravity --remove"))
    return 0


def antigravity_settings(config: LoadedConfig, url: str, key: str) -> dict[str, Any]:
    return {
        "gateway": {"enabled": True, "url": url, "apiKey": key, "wireProtocol": antigravity.PROTOCOL},
        "models": {
            "defaultModelId": ALIAS,
            "list": [{"modelId": model_id} for model_id in antigravity.model_ids(config)],
        },
    }


def _gemini_key(ctx: Ctx, gateway: Mapping[str, Any]) -> str:
    if found := antigravity.find_key(ctx.env):
        return found[1]
    if isinstance(gateway.get("apiKey"), str) and gateway["apiKey"]:
        return gateway["apiKey"]  # connected before, or a gateway of yours that imr now goes through
    if ctx.interactive:
        ctx.say(f"Antigravity needs a Gemini API key for this. Get one at {antigravity.KEY_PAGE}")
        if key := ctx.term.secret("Gemini API key (not shown):").strip():
            return key
    return antigravity.need_key(ctx.env)[1]


def _disconnect_antigravity(ctx: Ctx, args: argparse.Namespace, path: Path, before: dict) -> int:
    if not is_ours(before):
        ctx.say(f"Antigravity is not connected ({path} has nothing from imr).")
        return 0
    if not _agreed(ctx, args, f"Take imr and the API key out of {path}?"):
        return FAILED
    backup = path.with_name(path.name + BACKUP)
    old = _read_json(backup) if backup.exists() else {}
    after = dict(before)
    for name in ("gateway", "models"):
        after.pop(name, None)
        if name in old:
            after[name] = old[name]
    _write_private(path, after)
    ctx.say(f"Antigravity talks to Google directly again. {RESTART}")
    return 0


# ---------------------------------------------------------------------------------- files


def _agreed(ctx: Ctx, args: argparse.Namespace, question: str = "Change it?") -> bool:
    if args.yes or ctx.term.confirm(question):
        return True
    ctx.say("Nothing was changed.")
    return False


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as err:
        raise CliError(f"{path} cannot be read: {err}", FAILED) from None


def _read_json(path: Path) -> dict[str, Any]:
    text = _read_text(path)
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError as err:
        raise CliError(f"{path} is not valid JSON: {err}", FAILED, hint="fix it first") from None
    if not isinstance(data, dict):
        raise CliError(f"{path} is not a JSON object", FAILED, hint="fix it first")
    return data


def _back_up(path: Path, already: bool) -> None:
    """Keep the file as it was without imr. Connecting again must not replace that copy with ours."""
    if path.exists() and not already:
        shutil.copy2(path, path.with_name(path.name + BACKUP))


def _write_private(path: Path, data: Mapping[str, Any]) -> None:
    from intelligent_model_router.proxy.state import write_json

    write_json(path.resolve(), data)  # it holds a key: readable by the user only


def _write_text(path: Path, text: str) -> None:
    """Write the file as a whole, keeping its mode, and through a link if the user keeps it elsewhere."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


__all__ = ["antigravity_url", "codex_url", "register", "with_imr", "without_imr"]
