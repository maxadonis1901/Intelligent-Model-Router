"""The router as an MCP server over stdio (`imr mcp`), for Claude Code and any other MCP client.

Tools:
    score_prompt      a prompt's type and complexity
    route_prompt      the model a prompt would go to with the settings here, and why
    get_config        the settings in effect here: profile, tiers, type settings, models, files
    use_profile       switch profile, in your settings or this project's
    set_tiers         set the lines between models, for every prompt or for one type
    set_type_model    send a type to one model, keep it between two, or put it back

Nothing is sent anywhere: scoring runs on this machine, and route_prompt only says where a prompt would
go. A change is checked against the whole configuration before anything is written, and the result
says what changed and whether a setting elsewhere still wins over it.

The protocol is JSON-RPC 2.0, one message per line (MCP 2025-11-25, with 2025-06-18, 2025-03-26 and
2024-11-05 accepted). Only protocol messages go to stdout; prompts are never logged.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, TextIO

from jsonschema import Draft202012Validator

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig
    from intelligent_model_router.engine import Engine
    from intelligent_model_router.router import Router

logger = logging.getLogger(__name__)

PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
"""Newest first. A client asking for another version is offered the newest."""

SERVER_NAME = "intelligent-model-router"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602

MAX_PROMPT_CHARS = 1_000_000

INSTRUCTIONS = """\
Intelligent Model Router decides which Claude model each prompt goes to: easy prompts to a small, \
cheap model, hard ones to the strongest. In Codex the same levels are GPT models and in Antigravity \
Gemini models; route_prompt names those under "elsewhere". Use score_prompt or route_prompt to see how \
a prompt is judged and where it would go. Use get_config before changing anything, then use_profile, \
set_tiers or set_type_model, only when the person asks for a change. A change goes to this project's \
settings file (scope "project", shared with everyone working in it) unless the person asks for their own \
settings, used in every folder ("user"). Changes apply to the next prompt. For a visual editor, suggest \
`imr settings` in a terminal."""

DOWNLOAD_HINT = (
    "The routing model is not on this machine yet. Run `imr download` in a terminal (842 MB, once), "
    "then try again."
)


class ToolError(Exception):
    """A tool could not do what was asked. The message is shown to the model, so it says what to do."""


# ---------------------------------------------------------------------------------------- tools


@dataclass(frozen=True)
class Tool:
    name: str
    title: str
    description: str
    input_schema: dict
    run: Callable[[Tools, dict], dict]
    read_only: bool

    def listing(self) -> dict:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "title": self.title,
                "readOnlyHint": self.read_only,
                # A change replaces what the file had for that setting, so it is not merely additive.
                "destructiveHint": not self.read_only,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        }


def _schema(properties: dict, required: tuple[str, ...] = ()) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


_PROMPT = {"type": "string", "minLength": 1, "description": "The prompt, exactly as a person would type it."}
_SCOPE = {
    "type": "string",
    "enum": ["user", "project"],
    "default": "project",
    "description": (
        "'project' (the default) changes this project's settings file, shared with everyone who works "
        "in it. 'user' changes the person's own settings, used in every folder; use it only when asked."
    ),
}
_MODEL = {"type": "string", "minLength": 1, "description": "A model name: haiku, sonnet, opus, fable."}


def _elsewhere(config: LoadedConfig, level: str) -> dict[str, str]:
    """The GPT and the Gemini model of that level, for a person who works in Codex or Antigravity."""
    from intelligent_model_router.cli import gemini, openai, sides

    out = {}
    for side in (openai.SIDE, gemini.SIDE):
        targets = side.targets(config)
        if found := sides.nearest(level, sides.levels(config), targets):
            out[side.name] = targets[found].id
    return out


def _type_names() -> list[str]:
    from intelligent_model_router.config import type_names

    return type_names()


def _profile_names() -> list[str]:
    from intelligent_model_router.config import profiles

    return list(profiles())  # the tool's list of choices: yours are taken too, by name (see use_profile)


def tools() -> dict[str, Tool]:
    """Every tool, by name, in the order they are listed."""
    types = {"type": "string", "enum": _type_names(), "description": "A prompt type, as in get_config."}
    out = [
        Tool(
            "score_prompt",
            "Score a prompt",
            "The prompt's type (one of 24, such as debugging or architecture_planning) and complexity "
            "from 0 to 1, with how sure the model is of each. Scored on this machine; nothing is sent.",
            _schema({"prompt": _PROMPT}, ("prompt",)),
            lambda t, a: t.score(a["prompt"]),
            read_only=True,
        ),
        Tool(
            "route_prompt",
            "Where would a prompt go",
            "The model a prompt would be sent to with the settings in effect here, and why: its score, "
            "and which setting decided (tiers, a type setting, a rule, the context size or a fallback). "
            "'elsewhere' names the OpenAI and Gemini models of the same level. Nothing is sent or logged.",
            _schema(
                {
                    "prompt": _PROMPT,
                    "context_tokens": {
                        "type": "integer",
                        "minimum": 0,
                        "description": "The size of the whole conversation in tokens, so a model that "
                        "can hold it is chosen. Leave it out for a prompt on its own.",
                    },
                },
                ("prompt",),
            ),
            lambda t, a: t.route(a["prompt"], a.get("context_tokens")),
            read_only=True,
        ),
        Tool(
            "get_config",
            "Show the routing settings",
            "The settings in effect here: the profile and the others to choose from, the tiers (the "
            "lines between models), each type's own setting, rules, fallbacks, the models known, and "
            "the files they come from. Read this before changing anything.",
            _schema({}),
            lambda t, a: t.config_summary(),
            read_only=True,
        ),
        Tool(
            "use_profile",
            "Switch profile",
            "Switch to a profile: best-quality, balanced, save-money or max-savings. The file's own tiers, "
            "type settings, default model and unsure setting are removed, so the profile's apply; the "
            "result lists what was removed.",
            _schema(
                {
                    "profile": {"type": "string", "enum": _profile_names(), "description": "The profile."},
                    "scope": _SCOPE,
                },
                ("profile",),
            ),
            lambda t, a: t.use_profile(a["profile"], a.get("scope", "project")),
            read_only=False,
        ),
        Tool(
            "set_tiers",
            "Set the tiers",
            "Set the share of prompts each model gets, weakest model first, as text: 'haiku 30%, sonnet "
            "50%, opus 20%'. Or give the lines on the complexity score: 'haiku:0.3, sonnet:0.8, opus:1'. "
            "With a type, only that type's prompts use these tiers.",
            _schema(
                {
                    "tiers": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Weakest model first: 'haiku 30%, sonnet 50%, opus 20%'.",
                    },
                    "type": types,
                    "scope": _SCOPE,
                },
                ("tiers",),
            ),
            lambda t, a: t.set_tiers(a["tiers"], a.get("type"), a.get("scope", "project")),
            read_only=False,
        ),
        Tool(
            "set_type_model",
            "Set a type's model",
            "For one prompt type: always use one model (model), or keep it between two (min_model, "
            "max_model, either or both). reset: true removes this file's setting for the type, so the "
            "profile's applies again. score_only: true routes the type by its score alone, switching off "
            "the profile's setting too. Give exactly one of these choices.",
            _schema(
                {
                    "type": types,
                    "model": _MODEL,
                    "min_model": _MODEL,
                    "max_model": _MODEL,
                    "reset": {"type": "boolean", "description": "Back to the profile's setting."},
                    "score_only": {"type": "boolean", "description": "No setting at all; by score alone."},
                    "scope": _SCOPE,
                },
                ("type",),
            ),
            lambda t, a: t.set_type(a),
            read_only=False,
        ),
    ]
    return {tool.name: tool for tool in out}


class Tools:
    """What the tools do: the settings are read again before each call; the model loads when first
    needed and is freed after `proxy.idle_minutes` without use.
    """

    def __init__(
        self,
        cwd: str | Path | None = None,
        env: Mapping[str, str] | None = None,
        *,
        engine: Engine | None = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.cwd = Path(cwd or Path.cwd())
        self.env = os.environ if env is None else env
        self._engine = engine
        self._router: Router | None = None
        self._lock = threading.RLock()
        self._clock = clock
        self._last_use = clock()
        self._timer: threading.Timer | None = None

    # ------------------------------------------------------------------------------- settings

    def _config(self) -> LoadedConfig:
        from intelligent_model_router.config import ConfigError, load_config

        try:
            return load_config(cwd=self.cwd, env=self.env)
        except ConfigError as err:
            raise ToolError(_problems(err)) from None

    def _router_now(self) -> Router:
        """The router, with the settings as they are now on disk."""
        from intelligent_model_router.config import ConfigError
        from intelligent_model_router.router import Router

        with self._lock:
            try:
                if self._router is None:
                    self._router = Router(cwd=self.cwd, env=self.env, engine=self._engine, log=False)
                else:
                    self._router.reload()
            except ConfigError as err:
                raise ToolError(_problems(err)) from None
            return self._router

    # ------------------------------------------------------------------------------- the model

    def _model_ready(self, router: Router) -> None:
        from intelligent_model_router.engine import ModelSource, engine_kind, is_cached
        from intelligent_model_router.engine.remote import scorer_of

        if (
            router.engine_loaded
            or self._engine is not None
            or engine_kind(dict(self.env)) == "fake"
            or scorer_of(router.config) != "local"
        ):
            return
        if is_cached(ModelSource.from_config(router.config["model_source"])) is None:
            raise ToolError(DOWNLOAD_HINT)

    def _with_model(self, use: Callable[[Router], dict]) -> dict:
        from intelligent_model_router.engine import ModelError

        router = self._router_now()
        try:
            self._model_ready(router)
            out = use(router)
        except ModelError as err:
            raise ToolError(f"The routing model could not be loaded: {err}. Run `imr doctor`.") from None
        except (TypeError, ValueError) as err:
            raise ToolError(str(err)) from None
        self._used(router)
        return out

    def _used(self, router: Router) -> None:
        """Start the idle clock again; the model is freed when it runs out."""
        self._last_use = self._clock()
        minutes = float(router.config["proxy"].get("idle_minutes", 15))
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if minutes > 0:
                self._timer = threading.Timer(minutes * 60, self.idle_check)
                self._timer.daemon = True
                self._timer.start()

    def idle_check(self) -> bool:
        """Free the model if it has not been used for `idle_minutes`. True if it was freed."""
        with self._lock:
            router = self._router
            if router is None or not router.engine_loaded:
                return False
            minutes = float(router.config["proxy"].get("idle_minutes", 15))
            if minutes <= 0 or self._clock() - self._last_use < minutes * 60:
                return False
            router.unload()
            logger.info("the model was freed after %.0f idle minutes", minutes)
            return True

    def close(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self._router is not None:
                self._router.unload()

    # ------------------------------------------------------------------------------- reading

    def score(self, prompt: str) -> dict:
        return self._with_model(lambda r: r.score(_prompt(prompt)).as_dict())

    def route(self, prompt: str, context_tokens: int | None = None) -> dict:
        def ask(router: Router) -> dict:
            route = router.route(_prompt(prompt), context_tokens=context_tokens).as_dict()
            return route | {"elsewhere": _elsewhere(router.config, route["model"])}

        return self._with_model(ask)

    def config_summary(self) -> dict:
        from intelligent_model_router.config import (
            describe_setting,
            find_profile,
            find_project_config,
            format_tiers,
            model_table,
            profiles,
            scope_path,
            type_names,
        )

        config = self._config()
        own = config.own_changes()
        table = model_table(config.data)
        models = []
        for name in table.names():
            info = table.get(name)
            models.append({"name": name, "id": info.id, "label": info.label, "context": info.context})
        project = scope_path("project", cwd=self.cwd, env=self.env)
        return {
            "profile": {
                "name": config.profile,
                "label": find_profile(config.profile, self.env).label,
                "custom": bool(own),
                "changed_from_profile": own,
            },
            "profiles": [_profile(p) for p in profiles(self.env).values()],
            "mode": config.get("mode", "proxy"),
            "tiers": {"text": format_tiers(config["tiers"]), "set_by": config.origin("tiers")},
            "types": {name: describe_setting(s) for name, s in (config.get("types") or {}).items()},
            "type_names": type_names(),
            "default_model": config["default_model"],
            "unsure": config["unsure"],
            "rules": [{"match": r["match"], "setting": describe_setting(r)} for r in config.get("rules", [])],
            "fallbacks": config.get("fallbacks") or {},
            "models": models,
            "files": {
                "user": _file(scope_path("user", cwd=self.cwd, env=self.env)),
                "project": {**_file(project), "found": find_project_config(self.cwd) is not None},
            },
            "visual_editor": "imr settings  (in a terminal; --project for this project's settings)",
        }

    # ------------------------------------------------------------------------------- changing

    def use_profile(self, name: str, scope: str) -> dict:
        from intelligent_model_router.config import PROFILE_KEYS, UNSET, profiles

        every = profiles(self.env)
        if name not in every:
            raise ToolError(f"No profile named '{name}'. The profiles: {', '.join(every)}.")
        return self._save(scope, {"profile": name, **dict.fromkeys(PROFILE_KEYS, UNSET)})

    def set_tiers(self, text: str, type_: str | None, scope: str) -> dict:
        from intelligent_model_router.config import UNSET, ConfigError, parse_tiers

        try:
            tiers = parse_tiers(text)
        except ConfigError as err:
            raise ToolError(_problems(err, "These tiers cannot be read")) from None
        warnings = self._check_models([t["model"] for t in tiers])
        if type_:
            self._check_type(type_)
            changes: dict = {"types": {type_: {"tiers": tiers, **dict.fromkeys(_TYPE_KEYS[:3], UNSET)}}}
        else:
            changes = {"tiers": tiers}
        return self._save(scope, changes, warnings)

    def set_type(self, args: dict) -> dict:
        from intelligent_model_router.config import UNSET

        name = args["type"]
        self._check_type(name)
        chosen = [k for k in ("model", "min_model", "max_model", "reset", "score_only") if args.get(k)]
        limits = {"min_model", "max_model"}
        if not chosen or (len(chosen) > 1 and not set(chosen) <= limits):
            raise ToolError(
                "Give exactly one choice: model; or min_model and/or max_model; or reset: true; "
                "or score_only: true."
            )
        scope = args.get("scope", "project")
        if args.get("reset"):
            return self._save(scope, {"types": {name: UNSET}})
        if args.get("score_only"):
            return self._save(scope, {"types": {name: None}})
        setting = {key: args.get(key, UNSET) for key in _TYPE_KEYS}
        warnings = self._check_models([args[k] for k in ("model", "min_model", "max_model") if args.get(k)])
        return self._save(scope, {"types": {name: setting}}, warnings)

    def _check_models(self, names: list[str]) -> list[str]:
        from intelligent_model_router.config import model_name

        config = self._config()
        warnings = []
        for name in names:
            known, close = model_name(name, config.data)
            if close:
                raise ToolError(f"No model named '{name}'. Did you mean '{close}'?")
            if not known:
                warnings.append(f"'{name}' is not in the model list, so it is sent to the API as it is.")
        return warnings

    @staticmethod
    def _check_type(name: str) -> None:
        from intelligent_model_router.config import closest, type_names

        if name not in type_names():
            close = closest(name, type_names())
            raise ToolError(f"No type named '{name}'." + (f" Did you mean '{close}'?" if close else ""))

    def _save(self, scope: str, changes: dict, warnings: list[str] | None = None) -> dict:
        from intelligent_model_router.config import (
            ConfigError,
            changes_between,
            format_tiers,
            overriding,
            read_file,
            save,
            scope_path,
        )

        if scope not in ("user", "project"):
            raise ToolError("scope must be 'user' or 'project'.")
        path = scope_path(scope, cwd=self.cwd, env=self.env)  # type: ignore[arg-type]
        try:
            before = read_file(path)
            path, loaded = save(scope, changes, cwd=self.cwd, env=self.env)  # type: ignore[arg-type]
        except ConfigError as err:
            raise ToolError(_problems(err, "Nothing was saved")) from None
        after = read_file(path)
        warnings = list(warnings or [])
        for key, origin in overriding(loaded, scope, changes):  # type: ignore[arg-type]
            warnings.append(f"'{key}' is also set in the {origin}, which wins over this change.")
        return {
            "saved_to": str(path),
            "scope": scope,
            "changes": [c for c in changes_between(before, after) if not c.startswith("$schema")]
            or ["nothing changed; the file already had this"],
            "warnings": warnings,
            "now": {"profile": loaded.profile, "tiers": format_tiers(loaded["tiers"])},
            "applies": "from the next prompt",
        }


_TYPE_KEYS = ("model", "min_model", "max_model", "tiers")


def _prompt(text: str) -> str:
    if len(text) > MAX_PROMPT_CHARS:
        raise ValueError(f"the prompt is longer than {MAX_PROMPT_CHARS:,} characters")
    return text


def _profile(p) -> dict:
    from intelligent_model_router.config import format_tiers

    return {"name": p.name, "label": p.label, "summary": p.summary, "tiers": format_tiers(p.config["tiers"])}


def _file(path: Path) -> dict:
    return {"path": str(path), "exists": path.exists()}


def _problems(err: Exception, head: str = "The settings have problems") -> str:
    problems = getattr(err, "problems", None) or [str(err)]
    listed = "\n".join(f"- {p}" for p in problems)
    return f"{head}:\n{listed}\nFix them with `imr settings` or `imr config show` in a terminal."


# ------------------------------------------------------------------------------------ protocol


class Server:
    """Answers MCP messages. `handle` takes one decoded message and returns the reply, or None."""

    def __init__(self, tools_: Tools, *, version: str = "0.0.0"):
        self.tools = tools_
        self.catalog = tools()
        self.version = version
        self.protocol: str | None = None
        self._validators = {name: Draft202012Validator(t.input_schema) for name, t in self.catalog.items()}

    def handle_line(self, line: str) -> str | None:
        """One line in, one line out (or None for a notification)."""
        try:
            message = json.loads(line)
        except ValueError:
            return _dump(_error(None, PARSE_ERROR, "The message is not JSON."))
        if isinstance(message, list):  # a batch (2025-03-26 and earlier)
            if not message:
                return _dump(_error(None, INVALID_REQUEST, "An empty batch."))
            replies = [r for r in (self.handle(m) for m in message) if r is not None]
            return _dump(replies) if replies else None
        reply = self.handle(message)
        return None if reply is None else _dump(reply)

    def handle(self, message: Any) -> dict | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return _error(_id(message), INVALID_REQUEST, "Not a JSON-RPC 2.0 message.")
        method = message.get("method")
        if not isinstance(method, str):
            return (
                None
                if "id" in message and ("result" in message or "error" in message)
                else (_error(_id(message), INVALID_REQUEST, "No method."))
            )
        if "id" not in message:  # a notification: initialized, cancelled, ...
            return None
        mid = message["id"]
        params = message.get("params") or {}
        if not isinstance(params, dict):
            return _error(mid, INVALID_PARAMS, "params must be an object.")
        if method == "initialize":
            return _result(mid, self._initialize(params))
        if method == "ping":
            return _result(mid, {})
        if method == "tools/list":
            return _result(mid, {"tools": [t.listing() for t in self.catalog.values()]})
        if method == "tools/call":
            return self._call(mid, params)
        return _error(mid, METHOD_NOT_FOUND, f"Method not found: {method}")

    def _initialize(self, params: dict) -> dict:
        asked = params.get("protocolVersion")
        self.protocol = asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        return {
            "protocolVersion": self.protocol,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "title": "Intelligent Model Router", "version": self.version},
            "instructions": INSTRUCTIONS,
        }

    def _call(self, mid: Any, params: dict) -> dict:
        name = params.get("name")
        tool = self.catalog.get(name) if isinstance(name, str) else None
        if tool is None:
            return _error(mid, INVALID_PARAMS, f"Unknown tool: {name}. Tools: {', '.join(self.catalog)}.")
        args = params.get("arguments") or {}
        if not isinstance(args, dict):
            return _result(mid, _tool_error("arguments must be an object."))
        problems = sorted(self._validators[tool.name].iter_errors(args), key=lambda e: list(e.path))
        if problems:
            listed = "; ".join(_arg_problem(e) for e in problems)
            return _result(mid, _tool_error(f"The arguments are not right: {listed}."))
        try:
            out = tool.run(self.tools, args)
        except ToolError as err:
            return _result(mid, _tool_error(str(err)))
        except Exception as err:  # noqa: BLE001 - one failed call must not stop the server
            logger.exception("%s failed", tool.name)
            return _result(mid, _tool_error(f"{tool.name} failed: {type(err).__name__}: {err}"))
        # Compact: the text is read by the model, and every space is a token in the person's context.
        return _result(mid, {"content": [{"type": "text", "text": _dump(out)}], "structuredContent": out})

    def serve(self, inp: TextIO, out: TextIO) -> None:
        """Answer messages from `inp` until it closes. One message per line, each reply flushed."""
        for line in inp:
            if not line.strip():
                continue
            reply = self.handle_line(line)
            if reply is not None:
                out.write(reply + "\n")
                out.flush()


def _arg_problem(error: Any) -> str:
    where = ".".join(str(p) for p in error.path)
    return f"{where}: {error.message}" if where else error.message


def _id(message: Any) -> Any:
    return message.get("id") if isinstance(message, dict) else None


def _result(mid: Any, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def _error(mid: Any, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def _tool_error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _dump(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


# ------------------------------------------------------------------------------------ running


def run_stdio(cwd: str | Path | None = None, env: Mapping[str, str] | None = None) -> int:
    """Serve on this process's stdin and stdout until the client closes stdin.

    Anything else that writes to stdout (a library's progress bar, a stray print) would corrupt the
    protocol, so the protocol gets its own copy of stdout and file descriptor 1 is pointed at stderr.
    """
    from intelligent_model_router import __version__

    env = os.environ if env is None else env
    protocol_fd = os.dup(sys.stdout.fileno())
    sys.stdout.flush()
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    out = os.fdopen(protocol_fd, "w", encoding="utf-8", newline="\n")
    inp = open(sys.stdin.fileno(), encoding="utf-8", errors="replace", closefd=False)  # noqa: SIM115
    tools_ = Tools(cwd or env.get("CLAUDE_PROJECT_DIR") or Path.cwd(), env)
    try:
        Server(tools_, version=__version__).serve(inp, out)
    except (KeyboardInterrupt, BrokenPipeError):
        pass
    finally:
        tools_.close()
    return 0
