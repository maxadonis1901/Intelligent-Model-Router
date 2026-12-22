"""Config: the JSON Schema, extra checks, layering, profiles, and saving changes (docs/CONFIG.md).

Layers, lowest to highest: built-in defaults, the chosen profile, user config, project config,
environment variables, command-line flags. Objects merge key by key; lists and plain values are
replaced. In `types`, `fallbacks` and `models`, null removes what a lower layer set, and a type's
setting is replaced whole. Each file is checked on its own (the schema, then the shape of each setting),
then the merged result gets the checks that need every layer (lines in order, shares adding up to 100%,
models that can be ranked, regexes that compile).

Saving: `save` writes changes into the user or project file, keeps only what differs from what is
below it, checks the result as a whole before anything is written, and writes atomically.
"""

from __future__ import annotations

import copy
import difflib
import json
import os
import re
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft202012Validator

from intelligent_model_router.models import ModelTable

APP = "intelligent-model-router"
PROJECT_FILE = ".intelligent-model-router.json"
SCHEMA_URL = (
    "https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main/schema/config.schema.json"
)

# A project file (in a repository someone may have cloned) may change how prompts are routed, nothing
# else: not what runs (`command`, `target`), what scores prompts and where they are sent for it (`scorer`),
# which model files load (`model_source`), where requests and your key go (`proxy`), or where your prompts
# are written (`log`).
USER_ONLY_KEYS = ("proxy", "command", "target", "scorer", "model_source", "log")

# The settings a profile provides. Switching profile clears a file's own values for these.
PROFILE_KEYS = ("tiers", "types", "default_model", "unsure")
# In these, each key is its own setting: null removes it, and a lower layer's other keys stay.
KEYED = ("types", "fallbacks", "models")
SHARE_TOLERANCE = 0.001

Scope = Literal["user", "project"]


class ConfigError(ValueError):
    """The config is invalid. `problems` lists each one as "where: what"."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("invalid config:\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Layer:
    name: str  # "defaults", "profile balanced", "user config", ...
    source: str | None  # file path or None
    data: dict

    @property
    def label(self) -> str:
        return f"{self.name} ({self.source})" if self.source else self.name


@dataclass(frozen=True)
class Profile:
    name: str
    label: str
    summary: str
    config: dict
    path: str | None = None  # your own profile's file; None for a built-in one


@dataclass(frozen=True)
class LoadedConfig:
    data: dict
    layers: list[Layer] = field(default_factory=list)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    @property
    def profile(self) -> str:
        return self.data["profile"]

    def origin(self, key: str) -> str:
        """Which layer last set a top-level key."""
        for layer in reversed(self.layers):
            if key in layer.data:
                return layer.label
        return "defaults"

    def own_changes(self) -> dict[str, str]:
        """Profile settings changed above the profile, each with the layer that changed it last.

        Empty means the config is exactly its profile; otherwise it is "Custom, based on" that profile.
        """
        out = {}
        for layer in self.layers[2:]:
            for key in PROFILE_KEYS:
                if key in layer.data:
                    out[key] = layer.label
        return out


# ----------------------------------------------------------------------------------------- data


def _data(name: str) -> Any:
    return json.loads(resources.files("intelligent_model_router").joinpath("data", name).read_text("utf-8"))


@cache
def schema() -> dict:
    return _data("config.schema.json")


@cache
def _validator() -> Draft202012Validator:
    return Draft202012Validator(schema())


def defaults() -> dict:
    return copy.deepcopy(_data("defaults.json"))


@cache
def _profiles() -> dict[str, Profile]:
    raw = _data("profiles.json")
    return {
        name: Profile(name, p["label"], p["summary"], p["config"])
        for name, p in raw.items()
        if not name.startswith("$")
    }


def builtin_profiles() -> dict[str, Profile]:
    """The profiles that come with the library, in the order they are offered. Each `config` is a copy."""
    return {n: Profile(p.name, p.label, p.summary, copy.deepcopy(p.config)) for n, p in _profiles().items()}


def profiles(env: Mapping[str, str] | None = None) -> dict[str, Profile]:
    """Every profile you can use: the built-in ones, then your own (profile_files). Each `config` is a copy.

    Your own are read from the folder for `env`'s settings; one whose file has a problem is left out
    (`imr profile list` shows why).
    """
    from intelligent_model_router import profile_files

    out = builtin_profiles()
    mine, _broken = profile_files.mine(env)
    out.update(mine)
    return out


def find_profile(name: str, env: Mapping[str, str] | None = None) -> Profile:
    """The profile `name`: a built-in one, or one of your own. Raises ConfigError when there is none."""
    if name in _profiles():
        p = _profiles()[name]
        return Profile(p.name, p.label, p.summary, copy.deepcopy(p.config))
    from intelligent_model_router import profile_files

    found = profile_files.find(name, env)
    if found is None:
        names = list(profiles(env))
        listed = ", ".join(names)
        raise ConfigError(
            [
                f"profile: there is no profile named '{name}' here ({listed}){_suggest(name, names)}."
                f" If it is one of yours from another computer, bring it with: imr profile import FILE"
            ]
        )
    return found


def type_names() -> list[str]:
    return [t["name"] for t in _data("types.json")["types"]]


# ------------------------------------------------------------------------------ tiers and shares


def tier_kind(tiers: list[dict]) -> str:
    """'share' or 'upto': which kind of tier list this is (the first tier decides)."""
    return "share" if "share" in tiers[0] else "upto"


def lines(tiers: list[dict]) -> list[tuple[float, str]]:
    """(upto, model) for each tier, whichever way the tiers were written. The last line is 1.0."""
    if tier_kind(tiers) == "upto":
        return [(float(t["upto"]), t["model"]) for t in tiers]
    out, total = [], 0.0
    for t in tiers:
        total += float(t["share"])
        out.append((round(total, 4), t["model"]))
    out[-1] = (1.0, out[-1][1])
    return out


def shares(tiers: list[dict]) -> list[tuple[str, float]]:
    """(model, share) for each tier, whichever way the tiers were written."""
    out, below = [], 0.0
    for upto, model in lines(tiers):
        out.append((model, round(upto - below, 4)))
        below = upto
    return out


def format_tiers(tiers: list[dict]) -> str:
    """'haiku 20% · sonnet 40% · opus 30% · fable 10%'."""
    return " · ".join(f"{model} {_percent(share)}" for model, share in shares(tiers))


def _percent(x: float) -> str:
    p = round(x * 100, 1)
    return f"{p:g}%"


def parse_tiers(text: str) -> list[dict]:
    """Tiers from one line of text, as shares or as lines.

    Shares: 'haiku 30%, sonnet 50%, opus 20%' (they must add up to 100%).
    Lines: 'haiku:0.35, sonnet:0.7, opus:1'. Model names may contain ':'; the last one splits.
    """
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        raise ConfigError(["no tiers given; use e.g. 'haiku 30%, sonnet 50%, opus 20%'"])
    tiers, problems = [], []
    percent = re.compile(r"^(?P<model>.+?)\s*[: ]\s*(?P<n>\d+(?:\.\d+)?)\s*%$")
    if any(p.endswith("%") for p in parts):
        for part in parts:
            m = percent.match(part)
            if not m:
                problems.append(f"'{part}' should be a model and a share, e.g. 'sonnet 50%'")
                continue
            tiers.append({"share": round(float(m["n"]) / 100, 6), "model": m["model"].strip()})
        if not problems:
            total = sum(t["share"] for t in tiers)
            if abs(total - 1) > SHARE_TOLERANCE:
                problems.append(f"the shares add up to {_percent(total)}; make them add up to 100%")
    else:
        for part in parts:
            model, sep, upto = part.rpartition(":")
            try:
                value = float(upto)
            except ValueError:
                value = None
            if not sep or not model.strip() or value is None:
                problems.append(
                    f"'{part}' should be model:line, e.g. sonnet:0.7 (or use shares: 'sonnet 50%')"
                )
            else:
                tiers.append({"upto": value, "model": model.strip()})
    if problems:
        raise ConfigError(problems)
    return tiers


# ----------------------------------------------------------------------------- schema messages


def _where(path) -> str:
    out = ""
    for part in path:
        out += f"[{part}]" if isinstance(part, int) else (f".{part}" if out else str(part))
    return out or "config"


def _suggest(word: str, options) -> str:
    close = difflib.get_close_matches(str(word), list(options), n=1, cutoff=0.6)
    return f" (did you mean '{close[0]}'?)" if close else ""


_JSON_TYPES = {
    "number": "a number",
    "integer": "a whole number",
    "string": "text",
    "object": "an object",
    "array": "a list",
    "boolean": "true or false",
    "null": "null",
}


def _message(e) -> str:
    """One readable message for a jsonschema error."""
    v, inst, sch = e.validator, e.instance, e.schema
    props = sch.get("properties", {})
    if v == "additionalProperties":
        extra = sorted(set(inst) - set(props))
        return "; ".join(f"unknown setting '{k}'{_suggest(k, props)}" for k in extra)
    if v == "enum":
        hint = _suggest(inst, e.validator_value)
        return f"'{inst}' is not one of: {', '.join(map(str, e.validator_value))}{hint}"
    if v == "const":
        return f"must be {json.dumps(e.validator_value)}"
    if v == "type":
        want = e.validator_value if isinstance(e.validator_value, list) else [e.validator_value]
        return "must be " + " or ".join(_JSON_TYPES.get(str(t), str(t)) for t in want)
    if v in ("minimum", "maximum"):
        low, high = sch.get("minimum"), sch.get("maximum")
        if low is not None and high is not None:
            return f"{inst} is out of range: must be between {low} and {high}"
        return (
            f"{inst} is out of range: must be at least {low}"
            if low is not None
            else f"must be at most {high}"
        )
    if v == "exclusiveMinimum":
        return (
            f"{inst} is out of range: must be above {e.validator_value} and at most {sch.get('maximum', 1)}"
        )
    if v == "required":
        missing = [k for k in e.validator_value if k not in inst]
        return "missing " + ", ".join(f"'{k}'" for k in missing)
    if v == "minLength":
        return "must not be empty"
    if v == "minItems":
        return "needs at least one entry"
    if v == "pattern":
        return f"'{inst}' must look like owner/name"
    if v == "minProperties" and "match" in props:
        return "a rule needs 'match' and 'model', or 'min_model' and/or 'max_model'"
    if v == "minProperties" and "share" in props:
        return "each tier needs a 'model' and either a 'share' or an 'upto'"
    if v == "minProperties" and "tiers" in props:
        return "set 'model', 'min_model', 'max_model' or 'tiers' (or null to remove the setting)"
    return e.message


def _schema_problems(doc: Any) -> list[tuple[list, str]]:
    out = []
    for e in sorted(_validator().iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path]):
        if e.validator == "anyOf" and e.instance is not None:
            # "null, or a setting": report what is wrong with it as a setting.
            subs = [s for s in e.context or [] if s.relative_schema_path and s.relative_schema_path[0] == 1]
            for sub in subs or [e]:
                out.append((list(sub.absolute_path), _message(sub)))
            continue
        out.append((list(e.absolute_path), _message(e)))
    return out


def _tier_shape(tiers: Any, where: str) -> list[str]:
    if not isinstance(tiers, list) or not tiers or not all(isinstance(t, dict) for t in tiers):
        return []
    out = []
    for i, t in enumerate(tiers):
        if "share" in t and "upto" in t:
            out.append(f"{where}[{i}]: give either 'share' or 'upto', not both")
    kinds = {"share" if "share" in t else "upto" for t in tiers if ("share" in t) != ("upto" in t)}
    if len(kinds) > 1:
        out.append(f"{where}: give every tier a 'share', or every tier an 'upto' line, not a mix")
    return out


def _constraint_shape(setting: Any, where: str, allow_tiers: bool) -> list[str]:
    if not isinstance(setting, dict):
        return []
    keys = {"model", "min_model", "max_model", "tiers"} & set(setting)
    if "model" in keys and len(keys) > 1:
        others = ", ".join(f"'{k}'" for k in sorted(keys - {"model"}))
        return [f"{where}: 'model' means always that model, so it cannot go with {others}"]
    if allow_tiers and "tiers" in keys and len(keys) > 1:
        return [
            f"{where}: own 'tiers' cannot go with 'min_model' or 'max_model'; set the models in the tiers"
        ]
    return _tier_shape(setting.get("tiers"), f"{where}.tiers") if allow_tiers else []


def _shape_problems(doc: Mapping) -> list[str]:
    out = _tier_shape(doc.get("tiers"), "tiers")
    types = doc.get("types")
    if isinstance(types, dict):
        for name, setting in types.items():
            out += _constraint_shape(setting, f"types.{name}", allow_tiers=True)
    rules = doc.get("rules")
    if isinstance(rules, list):
        for i, rule in enumerate(rules):
            out += _constraint_shape(rule, f"rules[{i}]", allow_tiers=False)
    return out


def validate_file(doc: Any, label: str = "config") -> list[str]:
    """Problems of one config file on its own (all fields optional), each prefixed by `label`."""
    if not isinstance(doc, dict):
        return [f"{label}: must be a JSON object"]
    found = [f"{label}: {_where(p)}: {m}" for p, m in _schema_problems(doc)]
    return found + [f"{label}: {p}" for p in _shape_problems(doc)]


# ----------------------------------------------------------------------------- merged checks


def _tier_problems(tiers: list[dict], where: str) -> list[str]:
    if tier_kind(tiers) == "share":
        total = sum(float(t["share"]) for t in tiers)
        if abs(total - 1) > SHARE_TOLERANCE:
            return [f"{where}: the shares add up to {_percent(total)}; make them add up to 100%"]
        return []
    out = []
    for i in range(1, len(tiers)):
        a, b = tiers[i - 1]["upto"], tiers[i]["upto"]
        if b <= a:
            out.append(
                f"{where}: lines must go up in order: {where}[{i}].upto ({b}) is not above "
                f"{where}[{i - 1}].upto ({a})"
            )
    last = tiers[-1]["upto"]
    if last != 1:
        out.append(
            f"{where}: the last line is {last}, so scores above {last} have no model; end the last tier at 1"
        )
    return out


def routed_models(cfg: Mapping) -> list[tuple[str, str]]:
    """Every (where, model) the router can pick or compare, tiers first."""
    out = [(f"tiers[{i}]", t["model"]) for i, t in enumerate(cfg.get("tiers") or [])]
    for name, setting in (cfg.get("types") or {}).items():
        for key in ("model", "min_model", "max_model"):
            if key in setting:
                out.append((f"types.{name}.{key}", setting[key]))
        for i, t in enumerate(setting.get("tiers") or []):
            out.append((f"types.{name}.tiers[{i}]", t["model"]))
    for i, rule in enumerate(cfg.get("rules") or []):
        for key in ("model", "min_model", "max_model"):
            if key in rule:
                out.append((f"rules[{i}].{key}", rule[key]))
    if cfg.get("default_model"):
        out.append(("default_model", cfg["default_model"]))
    return out


def model_table(cfg: Mapping) -> ModelTable:
    return ModelTable.build(cfg.get("models"))


def ladder(cfg: Mapping, table: ModelTable | None = None) -> tuple[str, ...]:
    """The config's models from weakest to strongest (see models.ModelTable.ladder)."""
    if table is None:
        table = model_table(cfg)
    tier_models = [t["model"] for t in cfg.get("tiers") or []]
    return table.ladder(tier_models, [m for _, m in routed_models(cfg)])


def check(cfg: Mapping, origin=lambda _key: "config") -> list[str]:
    """Checks on the merged config that need every layer."""
    if not cfg.get("tiers"):
        return [f"{origin('tiers')}: no tiers: set 'tiers' or a profile"]
    out = [f"{origin('tiers')}: {p}" for p in _tier_problems(cfg["tiers"], "tiers")]
    for name, setting in cfg.get("types", {}).items():
        if "tiers" in setting:
            out += [
                f"{origin('types')}: {p}" for p in _tier_problems(setting["tiers"], f"types.{name}.tiers")
            ]

    table, table_problems = ModelTable.build_checked(cfg.get("models"))
    out += [f"{origin('models')}: {p}" for p in table_problems]
    order = table.ladder([t["model"] for t in cfg["tiers"]], [m for _, m in routed_models(cfg)])
    for where, model in routed_models(cfg):
        if model not in order:
            key = where.split(".")[0].split("[")[0]
            out.append(
                f"{origin(key)}: {where}: '{model}' has no rank, so it cannot be placed above or below the "
                f"others; put it in your tiers, or add it under 'models' with a 'rank'"
            )
    settings = [(f"types.{n}", s, "types") for n, s in cfg.get("types", {}).items()]
    settings += [(f"rules[{i}]", r, "rules") for i, r in enumerate(cfg.get("rules", []))]
    for where, setting, key in settings:
        low, high = setting.get("min_model"), setting.get("max_model")
        if low in order and high in order and order.index(low) > order.index(high):
            out.append(f"{origin(key)}: {where}: min_model '{low}' is above max_model '{high}'")

    for i, rule in enumerate(cfg.get("rules", [])):
        try:
            re.compile(rule["match"])
        except re.error as err:
            out.append(f"{origin('rules')}: rules[{i}].match: not a valid regular expression ({err})")
    for model, chain in (cfg.get("fallbacks") or {}).items():
        if model in (chain or []):
            out.append(f"{origin('fallbacks')}: fallbacks.{model}: a model cannot fall back to itself")
        if chain and len(set(chain)) != len(chain):
            out.append(f"{origin('fallbacks')}: fallbacks.{model}: a model is listed twice")
    for side in ("openai", "gemini"):
        side_models = ((cfg.get("proxy") or {}).get(side) or {}).get("models") or {}
        for name, value in side_models.items():
            if value is not None and name not in order:
                out.append(
                    f"{origin('proxy')}: proxy.{side}.models.{name}: '{name}' is not one of your models "
                    f"({', '.join(order)}){_suggest(name, order)}"
                )
    command = cfg.get("command")
    if command is not None and "{model}" not in command:
        out.append(f"{origin('command')}: command: must contain {{model}}")
    if cfg.get("target") == "command" and not command:
        out.append(
            f"{origin('target')}: target is 'command' but no command template is set; set it first, "
            'e.g. command: "aider --model {model} --message {prompt}"'
        )
    return out


# ----------------------------------------------------------------------------------- layering


def merge(base: dict, top: Mapping) -> dict:
    """`top` over `base`: objects merge by key, everything else is replaced.

    In `types`, `fallbacks` and `models`, null removes the key. A type's setting and a fallback chain are
    replaced whole; a model entry merges field by field.
    """
    out = copy.deepcopy(base)
    for key, value in top.items():
        if key in KEYED and isinstance(value, Mapping):
            inner = dict(out.get(key) or {})
            for name, setting in value.items():
                if setting is None:
                    inner.pop(name, None)
                elif key == "models" and isinstance(inner.get(name), dict):
                    inner[name] = merge(inner[name], setting)
                else:
                    inner[name] = copy.deepcopy(setting)
            out[key] = inner
        elif isinstance(value, Mapping) and isinstance(out.get(key), dict):
            out[key] = merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def user_config_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("IMR_CONFIG_HOME"):
        return Path(env["IMR_CONFIG_HOME"]) / "config.json"
    if sys.platform == "win32" and env.get("APPDATA"):
        return Path(env["APPDATA"]) / APP / "config.json"
    base = Path(env["XDG_CONFIG_HOME"]) if env.get("XDG_CONFIG_HOME") else Path.home() / ".config"
    return base / APP / "config.json"


def state_dir(env: Mapping[str, str] | None = None) -> Path:
    """Where the library keeps what it writes as it runs (the decision log, the proxy's state).

    IMR_STATE_HOME if set; else %LOCALAPPDATA% on Windows, ~/Library/Application Support on macOS and
    $XDG_STATE_HOME (default ~/.local/state) elsewhere, each with an intelligent-model-router folder.
    """
    env = os.environ if env is None else env
    if env.get("IMR_STATE_HOME"):
        return Path(env["IMR_STATE_HOME"])
    if sys.platform == "win32" and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / APP
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP
    base = Path(env["XDG_STATE_HOME"]) if env.get("XDG_STATE_HOME") else Path.home() / ".local" / "state"
    return base / APP


def find_project_config(cwd: str | Path | None = None) -> Path | None:
    """The nearest .intelligent-model-router.json in `cwd` or a parent directory."""
    here = Path(cwd or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if (d / PROJECT_FILE).is_file():
            return d / PROJECT_FILE
    return None


def project_config_path(cwd: str | Path | None = None) -> Path:
    """Where project settings are written: the existing file; else a new one at the top of the git
    repository `cwd` is in, so a change made from a subfolder applies to the whole project; else in `cwd`.
    """
    found = find_project_config(cwd)
    if found:
        return found
    here = Path(cwd or Path.cwd()).resolve()
    top = next((d for d in (here, *here.parents) if (d / ".git").exists()), here)
    return top / PROJECT_FILE


def scope_path(scope: Scope, *, cwd: str | Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """The file a scope's settings live in: your own, or this project's."""
    if scope == "user":
        return user_config_path(env)
    if scope == "project":
        env = os.environ if env is None else env
        explicit = env.get("IMR_PROJECT_CONFIG")
        return Path(explicit) if explicit else project_config_path(cwd)
    raise ValueError(f"unknown scope '{scope}'; use 'user' or 'project'")


# Environment variables that set one setting each: name -> (the setting's path, how the value is read).
# "text" as given, "number" a decimal, "whole" an integer, "flag" 1/0, true/false, yes/no or on/off.
ENV_SETTINGS: dict[str, tuple[tuple[str, ...], str]] = {
    "IMR_PROFILE": (("profile",), "text"),
    "IMR_TARGET": (("target",), "text"),
    "IMR_MODE": (("mode",), "text"),
    "IMR_DEFAULT_MODEL": (("default_model",), "text"),
    "IMR_TYPE_MIN_CONFIDENCE": (("type_min_confidence",), "number"),
    "IMR_UNSURE_BELOW": (("unsure", "below_confidence"), "number"),
    "IMR_UNSURE_ACTION": (("unsure", "action"), "text"),
    "IMR_UNSURE_CUT": (("unsure", "cut"), "flag"),
    "IMR_STEP_DOWN": (("session", "step_down"), "text"),
    "IMR_FOLLOWUPS": (("session", "followups"), "flag"),
    "IMR_LOG": (("log", "enabled"), "flag"),
    "IMR_LOG_PROMPTS": (("log", "prompts"), "flag"),
    "IMR_LOG_PATH": (("log", "path"), "text"),
    "IMR_PORT": (("proxy", "port"), "whole"),
    "IMR_UPSTREAM": (("proxy", "upstream"), "text"),
    "IMR_PROXY_IDLE": (("proxy", "idle_minutes"), "number"),
    "IMR_OPENAI_UPSTREAM": (("proxy", "openai", "upstream"), "text"),
    "IMR_GEMINI_UPSTREAM": (("proxy", "gemini", "upstream"), "text"),
    "IMR_COMMAND": (("command",), "text"),
    "IMR_SCORER": (("scorer",), "text"),
    "IMR_MODEL_REPO": (("model_source", "repo"), "text"),
    "IMR_MODEL_REVISION": (("model_source", "revision"), "text"),
    "IMR_MODEL_PATH": (("model_source", "path"), "text"),
    "IMR_DEVICE": (("model_source", "device"), "text"),
    "IMR_OFFLINE": (("model_source", "offline"), "flag"),
}
_TRUE = ("1", "true", "yes", "on")
_FALSE = ("0", "false", "no", "off", "")


def _env_layer(env: Mapping[str, str]) -> tuple[dict, list[str]]:
    data: dict = {}
    problems: list[str] = []

    def put(path, value):
        node = data
        for k in path[:-1]:
            node = node.setdefault(k, {})
        node[path[-1]] = value

    for name, (path, kind) in ENV_SETTINGS.items():
        if name not in env:
            continue
        raw = env[name]
        if kind == "text":
            put(path, raw)
        elif kind == "number":
            try:
                put(path, float(raw))
            except ValueError:
                problems.append(f"environment {name}: '{raw}' is not a number")
        elif kind == "whole":
            try:
                put(path, int(raw))
            except ValueError:
                problems.append(f"environment {name}: '{raw}' is not a whole number")
        elif raw.strip().lower() in _TRUE:
            put(path, True)
        elif raw.strip().lower() in _FALSE:
            put(path, False)
        else:
            problems.append(f"environment {name}: '{raw}' should be 1/0 or true/false")
    if "IMR_TIERS" in env:
        try:
            put(("tiers",), parse_tiers(env["IMR_TIERS"]))
        except ConfigError as err:
            problems += [f"environment IMR_TIERS: {p}" for p in err.problems]
    if "IMR_PRESET" in env and "IMR_PROFILE" not in env:
        problems.append("environment IMR_PRESET: presets are now profiles; set IMR_PROFILE instead")
    return data, problems


def read_file(path: str | Path, label: str | None = None) -> dict:
    """A config file's content; {} when it does not exist. Raises ConfigError if it is not JSON."""
    doc, errs = _read(Path(path), label or str(path))
    if errs:
        raise ConfigError(errs)
    return doc if doc is not None else {}


def _read(path: Path, label: str) -> tuple[dict | None, list[str]]:
    try:
        return json.loads(path.read_text("utf-8")), []
    except FileNotFoundError:
        return None, []
    except json.JSONDecodeError as err:
        return None, [f"{label}: not valid JSON (line {err.lineno}, column {err.colno}: {err.msg})"]
    except UnicodeDecodeError:
        return None, [f"{label}: not UTF-8 text"]
    except IsADirectoryError:
        return None, [f"{label}: is a folder, not a file"]


def load_config(
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    flags: Mapping | None = None,
    user_path: str | Path | None = None,
    project_path: str | Path | None = None,
    use_files: bool = True,
    replace: Mapping[Path, dict] | None = None,
) -> LoadedConfig:
    """Build the config from every layer. Raises ConfigError listing every problem found.

    `replace` gives the content to use for a file instead of what is on disk (to check a change before
    it is saved).
    """
    env = os.environ if env is None else env
    replace = {Path(k).resolve(): v for k, v in (replace or {}).items()}
    problems: list[str] = []
    found: list[Layer] = []

    if use_files:
        upath = Path(user_path) if user_path else user_config_path(env)
        explicit = project_path or env.get("IMR_PROJECT_CONFIG")
        ppath = Path(explicit) if explicit else find_project_config(cwd)
        if ppath is None and replace:
            new = project_config_path(cwd).resolve()
            ppath = new if new in replace else None
        if explicit and ppath is not None and not ppath.is_file() and ppath.resolve() not in replace:
            problems.append(f"project config ({ppath}): file not found")
        for name, path in (("user config", upath), ("project config", ppath)):
            if path is None:
                continue
            if path.resolve() in replace:
                doc, errs = replace[path.resolve()], []
            else:
                doc, errs = _read(path, f"{name} ({path})")
            problems += errs
            if name == "project config" and isinstance(doc, dict):
                problems += [
                    f"{name} ({path}): '{key}' can only be set in your own settings, not a project's"
                    for key in USER_ONLY_KEYS
                    if key in doc
                ]
            if doc is not None:
                found.append(Layer(name, str(path), doc))

    env_data, env_problems = _env_layer(env)
    problems += env_problems
    if env_data:
        found.append(Layer("environment", None, env_data))
    if flags:
        found.append(Layer("flags", None, dict(flags)))

    for layer in found:
        problems += validate_file(layer.data, layer.label)
    if problems:
        raise ConfigError(problems)

    profile = defaults()["profile"]
    for layer in found:
        profile = layer.data.get("profile", profile)
    base = Layer("defaults", None, defaults())
    layers = [base, Layer(f"profile {profile}", None, find_profile(profile, env).config), *found]
    data: dict = {}
    for layer in layers:
        data = merge(data, layer.data)
    data["profile"] = profile

    loaded = LoadedConfig(data, layers)
    problems = validate_file(data, "merged config") + check(data, loaded.origin)
    if problems:
        raise ConfigError(problems)
    return loaded


# ------------------------------------------------------------------------------------- editing


class _Unset:
    def __repr__(self) -> str:
        return "UNSET"


UNSET: Any = _Unset()
"""In `edit` and `save`: remove this key from the file, so the layers below decide it again."""


def edit(doc: Mapping, changes: Mapping) -> dict:
    """`changes` applied to one file's content. UNSET removes a key; None is written as null."""
    out = copy.deepcopy(dict(doc))
    for key, value in changes.items():
        if value is UNSET:
            out.pop(key, None)
        elif isinstance(value, Mapping) and isinstance(out.get(key), dict):
            out[key] = edit(out[key], value)
        else:
            out[key] = _strip_unset(value)
    return out


def _strip_unset(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _strip_unset(v) for k, v in value.items() if v is not UNSET}
    return copy.deepcopy(value)


def switch_profile(doc: Mapping, name: str, env: Mapping[str, str] | None = None) -> tuple[dict, dict]:
    """Set the profile and clear the file's own values for what profiles decide.

    Returns the new content and what was cleared, so the caller can say what the user loses.
    """
    find_profile(name, env)
    cleared = {k: copy.deepcopy(doc[k]) for k in PROFILE_KEYS if k in doc}
    new = edit(doc, {"profile": name, **dict.fromkeys(PROFILE_KEYS, UNSET)})
    return new, cleared


def write_file(path: str | Path, doc: Mapping) -> None:
    """Write a config file atomically: a reader sees the old file or the new one, never half of each."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            os.chmod(tmp, path.stat().st_mode & 0o777)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save(
    scope: Scope,
    changes: Mapping,
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[Path, LoadedConfig]:
    """Apply `changes` to the user or project file, check the whole config, then write the file.

    Nothing is written if the result is invalid (ConfigError lists why). Returns the file and the new
    config. A new file gets a `$schema` line so editors can check it as you type.
    """
    env = os.environ if env is None else env
    path = scope_path(scope, cwd=cwd, env=env)
    label = f"{scope} config ({path})"
    before = read_file(path, label)
    after = edit(before, changes)
    if not before and "$schema" not in after:
        after = {"$schema": SCHEMA_URL, **after}
    problems = validate_file(after, label)
    if problems:
        raise ConfigError(problems)
    kwargs: dict[str, Any] = {"user_path": path} if scope == "user" else {"project_path": path}
    loaded = load_config(cwd=cwd, env=env, replace={path: after}, **kwargs)
    write_file(path, after)
    return path, loaded


def changes_between(before: Mapping, after: Mapping, prefix: str = "") -> list[str]:
    """What differs, one line per setting: 'unsure.action: escalate → none'. For a review before saving."""
    out = []
    for key in list(before) + [k for k in after if k not in before]:
        where = f"{prefix}{key}"
        if key not in after:
            out.append(f"{where}: {_show(before[key])} → (removed)")
        elif key not in before:
            out.append(f"{where}: (not set) → {_show(after[key])}")
        elif isinstance(before[key], Mapping) and isinstance(after[key], Mapping):
            out += changes_between(before[key], after[key], f"{where}.")
        elif before[key] != after[key]:
            out.append(f"{where}: {_show(before[key])} → {_show(after[key])}")
    return out


def _show(value: Any) -> str:
    if _is_tiers(value):
        return format_tiers(value)
    return json.dumps(value, ensure_ascii=False)


def _is_tiers(value: Any) -> bool:
    """A complete tier list of one kind, so it can be shown as 'haiku 20% · sonnet 80%'."""
    if not isinstance(value, list) or not value:
        return False
    kinds = set()
    for t in value:
        if not isinstance(t, dict) or "model" not in t or len({"share", "upto"} & set(t)) != 1:
            return False
        kinds.add("share" in t)
    return len(kinds) == 1


# ----------------------------------------------------------------------------- names people type


def closest(word: str, options) -> str | None:
    """The option `word` is most likely a typo of, if any."""
    close = difflib.get_close_matches(str(word), list(options), n=1, cutoff=0.6)
    return close[0] if close else None


def model_name(name: str, cfg: Mapping) -> tuple[bool, str | None]:
    """Whether the model list knows `name` (a short name or an id) and, if it does not, the known name
    it is closest to, which is probably what was meant. Other ids are allowed, for models newer than
    the list.
    """
    table = model_table(cfg)
    if table.get(name).known:
        return True, None
    return False, closest(name, table.names())


def overriding(loaded: LoadedConfig, scope: Scope, changes: Mapping) -> list[tuple[str, str]]:
    """Of `changes`, just saved to the file for `scope`, the settings a higher layer still decides.

    Each is a dotted path ('types.security', 'unsure.action') with the layer that wins. Settings merge as
    `merge` does: a different type set in the project file does not hide your setting for this one.
    """
    order = ["user config", "project config", "environment", "flags"]
    above = [layer for layer in loaded.layers if layer.name in order[order.index(f"{scope} config") + 1 :]]
    out = []
    for path in _paths(changes):
        for layer in reversed(above):
            if _sets(layer.data, path):
                out.append((".".join(path), layer.label))
                break
    return out


def _paths(changes: Mapping, prefix: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
    """The settings a change touches: a type's or a fallback's whole entry, otherwise each leaf."""
    out = []
    for key, value in changes.items():
        path = (*prefix, key)
        if isinstance(value, Mapping) and value and not (prefix and prefix[0] in KEYED):
            out += _paths(value, path)
        else:
            out.append(path)
    return out


def _sets(data: Mapping, path: tuple[str, ...]) -> bool:
    """Whether `data` decides the setting at `path` (itself, or by replacing a part above it)."""
    here: Any = data
    for step in path:
        if not isinstance(here, Mapping):
            return True
        if step not in here:
            return False
        here = here[step]
    return True


def describe_setting(setting: Mapping) -> str:
    """A type's or a rule's setting in words: 'always opus', 'at least sonnet, at most opus'."""
    if "model" in setting:
        return f"always {setting['model']}"
    if "tiers" in setting:
        return f"own tiers: {format_tiers(setting['tiers'])}"
    parts = []
    if "min_model" in setting:
        parts.append(f"at least {setting['min_model']}")
    if "max_model" in setting:
        parts.append(f"at most {setting['max_model']}")
    return ", ".join(parts)
