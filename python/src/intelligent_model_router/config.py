"""Config: the shared JSON Schema, extra checks, layering and presets (docs/CONFIG.md).

Layers, lowest to highest: built-in defaults, the chosen preset, user config, project config,
environment variables, command-line flags. Objects merge key by key; lists and plain values are
replaced; a type set to null in a higher layer removes that type's setting. Each file is checked
against the schema on its own, then the merged result gets the checks a schema cannot express
(ranges in order and ending at 1, rule models that have a rank, regexes that compile).
"""

from __future__ import annotations

import copy
import difflib
import json
import os
import re
import sys
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

APP = "intelligent-model-router"
PROJECT_FILE = ".intelligent-model-router.json"
ENV_PREFIX = "IMR_"


class ConfigError(ValueError):
    """The config is invalid. `problems` lists each one as "where: what"."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("invalid config:\n" + "\n".join(f"  - {p}" for p in problems))


@dataclass(frozen=True)
class Layer:
    name: str  # "defaults", "preset balanced", "user config", ...
    source: str | None  # file path or None
    data: dict

    @property
    def label(self) -> str:
        return f"{self.name} ({self.source})" if self.source else self.name


@dataclass(frozen=True)
class LoadedConfig:
    data: dict
    layers: list[Layer] = field(default_factory=list)

    def __getitem__(self, key: str) -> Any:
        return self.data[key]

    def origin(self, key: str) -> str:
        """Which layer last set a top-level key."""
        for layer in reversed(self.layers):
            if key in layer.data:
                return layer.label
        return "defaults"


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


def presets() -> dict[str, dict]:
    return {k: v for k, v in _data("presets.json").items() if not k.startswith("$")}


def type_names() -> list[str]:
    return [t["name"] for t in _data("types.json")["types"]]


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
    "string": "text",
    "object": "an object",
    "array": "a list",
    "boolean": "true or false",
}


def _message(e) -> str:
    """One readable message for a jsonschema error."""
    v, inst, sch = e.validator, e.instance, e.schema
    if v == "additionalProperties":
        extra = sorted(set(inst) - set(sch.get("properties", {})))
        known = sch.get("properties", {})
        return "; ".join(f"unknown setting '{k}'{_suggest(k, known)}" for k in extra)
    if v == "enum":
        hint = _suggest(inst, e.validator_value)
        return f"'{inst}' is not one of: {', '.join(map(str, e.validator_value))}{hint}"
    if v == "const":
        return f"must be {json.dumps(e.validator_value)}"
    if v == "type":
        want = e.validator_value if isinstance(e.validator_value, list) else [e.validator_value]
        return "must be " + " or ".join(_JSON_TYPES.get(t, t) for t in want)
    if v in ("minimum", "maximum"):
        return f"{inst} is out of range: must be between {sch.get('minimum', 0)} and {sch.get('maximum', 1)}"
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
    if v in ("minProperties", "maxProperties") and "match" in sch.get("properties", {}):
        return "a rule needs 'match' and exactly one of 'model', 'min_model' or 'max_model'"
    return e.message


def _schema_problems(doc: Any) -> list[tuple[list, str]]:
    out = []
    for e in sorted(_validator().iter_errors(doc), key=lambda e: [str(p) for p in e.absolute_path]):
        if e.validator == "oneOf" and isinstance(e.instance, dict):  # a type's setting
            keys = {"model", "tiers"} & set(e.instance)
            if len(keys) != 1:
                out.append((list(e.absolute_path), "set either 'model' or 'tiers' (exactly one)"))
                continue
            branch = 1 if keys == {"model"} else 2
            for sub in e.context or []:
                if sub.relative_schema_path and sub.relative_schema_path[0] == branch:
                    out.append((list(sub.absolute_path), _message(sub)))
            continue
        out.append((list(e.absolute_path), _message(e)))
    return out


def validate_file(doc: Any, label: str = "config") -> list[str]:
    """Schema problems of one config file (all fields optional), each prefixed by `label`."""
    if not isinstance(doc, dict):
        return [f"{label}: must be a JSON object"]
    return [f"{label}: {_where(p)}: {m}" for p, m in _schema_problems(doc)]


# ----------------------------------------------------------------------------- merged checks


def _tier_problems(tiers: list[dict], where: str) -> list[str]:
    out = []
    for i in range(1, len(tiers)):
        a, b = tiers[i - 1]["upto"], tiers[i]["upto"]
        if b <= a:
            out.append(
                f"{where}: ranges must go up in order: {where}[{i}].upto ({b}) is not above "
                f"{where}[{i - 1}].upto ({a})"
            )
    last = tiers[-1]["upto"]
    if last != 1:
        out.append(
            f"{where}: the last range ends at {last}, so scores above {last} have no model; "
            f"end the last range at 1.0"
        )
    return out


def check(cfg: Mapping, origin=lambda key: "config") -> list[str]:
    """Checks on the merged config that the schema cannot express."""
    out = [f"{origin('tiers')}: {p}" for p in _tier_problems(cfg["tiers"], "tiers")]
    for name, setting in cfg.get("types", {}).items():
        if "tiers" in setting:
            out += [
                f"{origin('types')}: {p}" for p in _tier_problems(setting["tiers"], f"types.{name}.tiers")
            ]
    ranked = [t["model"] for t in cfg["tiers"]]
    for i, rule in enumerate(cfg.get("rules", [])):
        try:
            re.compile(rule["match"])
        except re.error as err:
            out.append(f"{origin('rules')}: rules[{i}].match: not a valid regular expression ({err})")
        for key in ("min_model", "max_model"):
            if key in rule and rule[key] not in ranked:
                out.append(
                    f"{origin('rules')}: rules[{i}].{key}: '{rule[key]}' is not in the global tiers, so it "
                    f"has no rank; use one of: {', '.join(ranked)}"
                )
    command = cfg.get("command")
    if command is not None and "{model}" not in command:
        out.append(f"{origin('command')}: command: must contain {{model}}")
    if cfg.get("target") == "command" and not command:
        out.append(f"{origin('target')}: target is 'command' but no command template is set")
    return out


# ----------------------------------------------------------------------------------- layering


def merge(base: dict, top: Mapping) -> dict:
    """`top` over `base`: objects merge by key, everything else is replaced. Types replace whole."""
    out = copy.deepcopy(base)
    for key, value in top.items():
        if key == "types" and isinstance(value, Mapping):
            types = dict(out.get("types") or {})
            for name, setting in value.items():
                if setting is None:
                    types.pop(name, None)
                else:
                    types[name] = copy.deepcopy(setting)
            out["types"] = types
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


def find_project_config(cwd: str | Path | None = None) -> Path | None:
    """The nearest .intelligent-model-router.json in `cwd` or a parent directory."""
    here = Path(cwd or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if (d / PROJECT_FILE).is_file():
            return d / PROJECT_FILE
    return None


def project_config_path(cwd: str | Path | None = None) -> Path:
    """Where project settings are written: the existing file, or a new one in `cwd`."""
    return find_project_config(cwd) or Path(cwd or Path.cwd()).resolve() / PROJECT_FILE


def parse_tiers(text: str) -> list[dict]:
    """'haiku:0.35,sonnet:0.7,opus:1' -> tiers. Model names may contain ':'; the last one splits."""
    tiers, problems = [], []
    for part in [p.strip() for p in text.split(",") if p.strip()]:
        model, sep, upto = part.rpartition(":")
        try:
            value = float(upto)
        except ValueError:
            value = None
        if not sep or not model or value is None:
            problems.append(f"'{part}' should be model:upto, e.g. sonnet:0.7")
        else:
            tiers.append({"upto": value, "model": model})
    if problems or not tiers:
        raise ConfigError(problems or ["no ranges given; use e.g. haiku:0.35,sonnet:0.7,opus:1"])
    return tiers


def _env_layer(env: Mapping[str, str]) -> tuple[dict, list[str]]:
    data: dict = {}
    problems: list[str] = []

    def number(name):
        try:
            return float(env[name])
        except ValueError:
            problems.append(f"environment {name}: '{env[name]}' is not a number")
            return None

    def flag(name):
        value = env[name].strip().lower()
        if value in ("1", "true", "yes", "on"):
            return True
        if value in ("0", "false", "no", "off", ""):
            return False
        problems.append(f"environment {name}: '{env[name]}' should be 1/0 or true/false")
        return None

    plain = {"IMR_PRESET": ("preset",), "IMR_TARGET": ("target",), "IMR_DEFAULT_MODEL": ("default_model",)}
    plain |= {"IMR_COMMAND": ("command",), "IMR_UNSURE_ACTION": ("unsure", "action")}
    plain |= {f"IMR_MODEL_{k.upper()}": ("model_source", k) for k in ("repo", "revision", "variant", "path")}
    numbers = {
        "IMR_TYPE_MIN_CONFIDENCE": ("type_min_confidence",),
        "IMR_UNSURE_BELOW": ("unsure", "below_confidence"),
    }

    def put(path, value):
        node = data
        for k in path[:-1]:
            node = node.setdefault(k, {})
        node[path[-1]] = value

    for name, path in plain.items():
        if name in env:
            put(path, env[name])
    for name, path in numbers.items():
        if name in env and (value := number(name)) is not None:
            put(path, value)
    if "IMR_OFFLINE" in env and (value := flag("IMR_OFFLINE")) is not None:
        put(("model_source", "offline"), value)
    if "IMR_TIERS" in env:
        try:
            put(("tiers",), parse_tiers(env["IMR_TIERS"]))
        except ConfigError as err:
            problems += [f"environment IMR_TIERS: {p}" for p in err.problems]
    return data, problems


def _read(path: Path, label: str) -> tuple[dict | None, list[str]]:
    try:
        return json.loads(path.read_text("utf-8")), []
    except FileNotFoundError:
        return None, []
    except json.JSONDecodeError as err:
        return None, [f"{label}: not valid JSON (line {err.lineno}, column {err.colno}: {err.msg})"]


def load_config(
    *,
    cwd: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    flags: Mapping | None = None,
    user_path: str | Path | None = None,
    project_path: str | Path | None = None,
    use_files: bool = True,
) -> LoadedConfig:
    """Build the config from every layer. Raises ConfigError listing every problem found."""
    env = os.environ if env is None else env
    problems: list[str] = []
    found: list[Layer] = []

    if use_files:
        upath = Path(user_path) if user_path else user_config_path(env)
        explicit = project_path or env.get("IMR_PROJECT_CONFIG")
        ppath = Path(explicit) if explicit else find_project_config(cwd)
        if explicit and not ppath.is_file():
            problems.append(f"project config ({ppath}): file not found")
        for name, path in (("user config", upath), ("project config", ppath)):
            if path is None:
                continue
            doc, errs = _read(path, f"{name} ({path})")
            problems += errs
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

    preset = defaults()["preset"]
    for layer in found:
        preset = layer.data.get("preset", preset)
    base = Layer("defaults", None, defaults())
    layers = [base, Layer(f"preset {preset}", None, presets()[preset]), *found]
    data: dict = {}
    for layer in layers:
        data = merge(data, layer.data)
    data["preset"] = preset

    loaded = LoadedConfig(data, layers)
    problems = validate_file(data, "merged config") + check(data, loaded.origin)
    if problems:
        raise ConfigError(problems)
    return loaded
