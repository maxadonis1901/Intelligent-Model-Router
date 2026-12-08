"""Your own profiles: one short text file each, easy to read, change by hand and share.

They live in a `profiles` folder next to your own settings file, one `<name>.txt` per profile:

    # Intelligent Model Router profile
    name: night-owl
    label: Night owl
    about: Haiku for the easy half, Opus only for the hardest 5%.
    tiers: haiku 50%, sonnet 45%, opus 5%
    default: sonnet
    unsure: escalate
    type security: at least opus

`tiers` lists the models from the easiest prompts to the hardest, each with its share. `default` is the
model used when the router cannot run, `unsure` what happens when it is not sure how hard a prompt is
(escalate, default or none). Each `type NAME:` line is one prompt type's setting: `always X`,
`at least X`, `at most X` (or both, after a comma), or `tiers ...` of its own. Lines starting with #
are notes. A profile only says how prompts are shared between models, so one from someone else cannot
change anything else on your computer.

A profile also travels as one line of text, its share code: `imr1.` and the file's lines, compressed.
`imr profile share NAME` prints it; `imr profile import CODE` (or the file) adds it on another computer.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import tempfile
import zlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from intelligent_model_router.config import (
    ConfigError,
    Profile,
    _tier_problems,
    builtin_profiles,
    format_tiers,
    parse_tiers,
    shares,
    type_names,
    user_config_path,
    validate_file,
)

FOLDER = "profiles"
SUFFIX = ".txt"
CODE_PREFIX = "imr1."
MAX_TEXT = 20_000  # characters; a profile is a few hundred
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
UNSURE = ("escalate", "default", "none")
HEADER = "# Intelligent Model Router profile"
KEYS = ("name", "label", "about", "tiers", "default", "unsure")


# ------------------------------------------------------------------------------------ where


def folder(env: Mapping[str, str] | None = None) -> Path:
    """Where your profiles are kept: a `profiles` folder next to your own settings file."""
    return user_config_path(env).parent / FOLDER


def path_for(name: str, env: Mapping[str, str] | None = None) -> Path:
    return folder(env) / f"{name}{SUFFIX}"


def slug(text: str) -> str:
    """A profile name from any text: 'Night Owl!' -> 'night-owl'."""
    out = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return out[:40].strip("-")


def _clean(text: str, size: int) -> str:
    """Text from a profile someone else made, safe to print: no control characters, not too long."""
    out = "".join(ch if ch.isprintable() else " " for ch in text)
    return " ".join(out.split())[:size]


def name_problem(name: str) -> str | None:
    """Why `name` cannot be one of your profiles' names, or None when it can."""
    if not NAME.match(name):
        return "use small letters, digits and dashes (up to 40), e.g. night-owl"
    if name in builtin_profiles():
        return f"'{name}' is a built-in profile; pick another name"
    if name in _WINDOWS_RESERVED:
        return f"'{name}' cannot be a file name on Windows; pick another name"
    return None


_WINDOWS_RESERVED = {"con", "prn", "aux", "nul"} | {f"{p}{i}" for p in ("com", "lpt") for i in range(10)}


# ------------------------------------------------------------------------------- the text


def to_text(profile: Profile, *, notes: bool = True) -> str:
    """The profile as its file's lines. Without `notes`, only the settings (for a share code)."""
    cfg = profile.config
    out = []
    if notes:
        out += [
            HEADER,
            "# Use it on another computer: imr profile import <this file>",
            "# tiers: easiest prompts first · default: when the router cannot run · unsure: escalate,",
            "# default or none · type NAME: always X, at least X, at most X, or tiers ...",
        ]
    out += [f"name: {profile.name}", f"label: {profile.label}"]
    if profile.summary:
        out.append(f"about: {profile.summary}")
    out.append(f"tiers: {_tiers_text(cfg['tiers'])}")
    out.append(f"default: {cfg['default_model']}")
    out.append(f"unsure: {(cfg.get('unsure') or {}).get('action', 'escalate')}")
    for name, setting in (cfg.get("types") or {}).items():
        out.append(f"type {name}: {type_text(setting)}")
    return "\n".join(out) + "\n"


def _tiers_text(tiers: list[dict]) -> str:
    # Exact shares, not the 0.1% the screen shows: six tiers of 16.67% shown as 16.7% add up to 100.2%,
    # and the file would not read back.
    return ", ".join(f"{model} {round(share * 100, 4):g}%" for model, share in shares(tiers))


def type_text(setting: Mapping[str, Any]) -> str:
    """One type's setting in words: 'always haiku', 'at least opus, at most fable', 'tiers ...'."""
    if setting.get("model"):
        return f"always {setting['model']}"
    if setting.get("tiers"):
        return f"tiers {_tiers_text(setting['tiers'])}"
    parts = []
    if setting.get("min_model"):
        parts.append(f"at least {setting['min_model']}")
    if setting.get("max_model"):
        parts.append(f"at most {setting['max_model']}")
    return ", ".join(parts)


def _type_setting(text: str, where: str) -> dict:
    words = text.strip()
    lower = words.lower()
    if lower.startswith("always "):
        return {"model": words[7:].strip()}
    if lower.startswith("tiers"):
        try:
            return {"tiers": parse_tiers(words[5:].lstrip(" :"))}
        except ConfigError as err:
            raise ConfigError([f"{where}: {p}" for p in err.problems]) from None
    setting: dict[str, str] = {}
    for part in (p.strip() for p in words.split(",")):
        low = part.lower()
        if low.startswith("at least ") and "min_model" not in setting:
            setting["min_model"] = part[9:].strip()
        elif low.startswith("at most ") and "max_model" not in setting:
            setting["max_model"] = part[8:].strip()
        else:
            raise ConfigError(
                [f"{where}: '{part}' should be 'always X', 'at least X', 'at most X' or 'tiers ...'"]
            )
    return setting


def parse(text: str, *, name: str | None = None, source: str = "profile") -> Profile:
    """A profile from its file's lines, its share code or its JSON. Raises ConfigError listing what is wrong.

    `name`, when given, is used instead of the one in the text (say, to import a profile under another
    name).
    """
    text = text.lstrip("\ufeff").strip()  # Windows editors may start the file with a byte order mark
    if text.startswith(CODE_PREFIX):
        text = decode(text)
    if len(text) > MAX_TEXT:
        raise ConfigError([f"{source}: too long for a profile"])
    if text.startswith("{"):
        return _from_json(text, name, source)

    found: dict[str, str] = {}
    types: dict[str, dict] = {}
    problems: list[str] = []
    known_types = type_names()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        where = f"{source}, line {number}"
        key, sep, value = line.partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            problems.append(f"{where}: '{line}' should be 'key: value', e.g. 'tiers: haiku 30%, sonnet 70%'")
        elif key.startswith("type "):
            type_name = key[5:].strip()
            if type_name not in known_types:
                problems.append(f"{where}: '{type_name}' is not a prompt type (see: imr types)")
            elif type_name in types:
                problems.append(f"{where}: type {type_name} is set twice")
            else:
                try:
                    types[type_name] = _type_setting(value, where)
                except ConfigError as err:
                    problems += err.problems
        elif key not in KEYS:
            problems.append(f"{where}: '{key}' is not a profile setting ({', '.join(KEYS)}, type NAME)")
        elif key in found:
            problems.append(f"{where}: {key} is set twice")
        else:
            found[key] = value

    name = name or found.get("name") or slug(found.get("label", ""))
    if not name:
        problems.append(f"{source}: no name; add a line like 'name: night-owl'")
    elif (problem := name_problem(name)) is not None:
        problems.append(f"{source}: name '{name}': {problem}")
    if not found.get("tiers"):
        problems.append(f"{source}: no tiers; add a line like 'tiers: haiku 30%, sonnet 50%, opus 20%'")
    if problems:
        raise ConfigError(problems)

    try:
        tiers = parse_tiers(found["tiers"])
    except ConfigError as err:
        raise ConfigError([f"{source}: tiers: {p}" for p in err.problems]) from None
    unsure = found.get("unsure", "escalate").lower()
    if unsure not in UNSURE:
        raise ConfigError([f"{source}: unsure: '{unsure}' should be escalate, default or none"])
    config = {"tiers": tiers, "types": types, "unsure": {"action": unsure}}
    if default := found.get("default") or _middle_model(tiers):
        config["default_model"] = default
    label = _clean(found.get("label", ""), 60) or name.replace("-", " ").capitalize()
    about = _clean(found.get("about", ""), 300) or summary_of(config)
    return _checked(Profile(name, label, about, config), source)


def _from_json(text: str, name: str | None, source: str) -> Profile:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as err:
        raise ConfigError([f"{source}: not valid JSON ({err.msg}, line {err.lineno})"]) from None
    if not isinstance(doc, dict) or not isinstance(doc.get("config"), dict):
        raise ConfigError([f"{source}: JSON profile needs a 'config' object"])
    name = name or str(doc.get("name") or slug(str(doc.get("label") or "")))
    if (problem := name_problem(name)) is not None:
        raise ConfigError([f"{source}: name '{name}': {problem}"])
    allowed = {"tiers", "types", "default_model", "unsure"}
    extra = sorted(set(doc["config"]) - allowed)
    if extra:
        raise ConfigError(
            [f"{source}: a profile sets only {', '.join(sorted(allowed))}, not {', '.join(extra)}"]
        )
    config = {"types": {}, "unsure": {"action": "escalate"}, **doc["config"]}
    if "default_model" not in config and (middle := _middle_model(config.get("tiers"))):
        config["default_model"] = middle
    label = _clean(str(doc.get("label") or ""), 60) or name.replace("-", " ").capitalize()
    about = _clean(str(doc.get("summary") or doc.get("about") or ""), 300)
    return _checked(Profile(name, label, about, config), source)


def _checked(profile: Profile, source: str) -> Profile:
    problems = validate_file(profile.config, source)
    cfg = profile.config
    if not problems and not cfg.get("tiers"):
        problems.append(f"{source}: no tiers")
    if not problems:
        problems += _tier_problems(cfg["tiers"], f"{source}: tiers")
        for type_name, setting in cfg.get("types", {}).items():
            if not isinstance(setting, dict):
                problems.append(f"{source}: type {type_name}: give a setting such as 'at least opus'")
            elif setting.get("tiers"):
                problems += _tier_problems(setting["tiers"], f"{source}: type {type_name}")
    if problems:
        raise ConfigError(problems)
    if not profile.summary:
        profile = Profile(profile.name, profile.label, summary_of(cfg), cfg)
    return profile


def _middle_model(tiers: Any) -> str | None:
    """The model that takes the middle prompt: the default when none is named. None when the tiers are
    too broken to say; checking the profile then says what is wrong with them."""
    from intelligent_model_router.config import lines

    try:
        return next((model for upto, model in lines(tiers) if upto >= 0.5), None)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return None


def summary_of(config: Mapping[str, Any]) -> str:
    """A line about what a profile does: its tiers and any floors."""
    out = format_tiers(config["tiers"])
    floors = [f"{n} {type_text(s)}" for n, s in (config.get("types") or {}).items()]
    if floors:
        out += ". " + "; ".join(floors).capitalize()
    return out + "."


# ------------------------------------------------------------------------------ share codes


def encode(profile: Profile) -> str:
    """The profile as one line to paste anywhere: 'imr1.' and its settings, compressed."""
    raw = zlib.compress(to_text(profile, notes=False).encode("utf-8"), 9)
    return CODE_PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode(code: str) -> str:
    """The text inside a share code. Raises ConfigError if the code is broken or cut short."""
    body = "".join(code.split())[len(CODE_PREFIX) :]
    broken = ConfigError(
        ["share code: it does not read back; copy all of it, from imr1. to the last character"]
    )
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        unzip = zlib.decompressobj()
        data = unzip.decompress(raw, MAX_TEXT + 1)  # never more than this, whatever the code holds
        text = data.decode("utf-8")
    except (binascii.Error, zlib.error, UnicodeDecodeError, ValueError):
        raise broken from None
    if len(data) > MAX_TEXT:
        raise ConfigError(["share code: too long for a profile"])
    if not unzip.eof:
        raise broken
    return text


# ------------------------------------------------------------------------------- the folder


def mine(env: Mapping[str, str] | None = None) -> tuple[dict[str, Profile], dict[str, list[str]]]:
    """Your profiles by name, and the files that could not be read with what is wrong in each."""
    found: dict[str, Profile] = {}
    broken: dict[str, list[str]] = {}
    try:
        files = sorted(folder(env).glob(f"*{SUFFIX}"))
    except OSError:
        return found, broken
    for file in files:
        name = file.stem
        try:
            text = file.read_text("utf-8")
            profile = parse(text, name=name, source=str(file))
        except (OSError, UnicodeDecodeError) as err:
            broken[name] = [f"{file}: {err}"]
            continue
        except ConfigError as err:
            broken[name] = err.problems
            continue
        except Exception as err:  # one odd file must never hide the others or stop imr
            broken[name] = [f"{file}: could not be read ({type(err).__name__}: {err})"]
            continue
        found[name] = Profile(profile.name, profile.label, profile.summary, profile.config, str(file))
    return found, broken


def find(name: str, env: Mapping[str, str] | None = None) -> Profile | None:
    """Your profile `name`, or None when there is no file for it. Raises ConfigError if it is broken."""
    if not NAME.match(name):
        return None
    file = path_for(name, env)
    try:
        text = file.read_text("utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as err:
        raise ConfigError([f"profile {name} ({file}): {err}"]) from None
    profile = parse(text, name=name, source=f"profile {name} ({file})")
    return Profile(profile.name, profile.label, profile.summary, profile.config, str(file))


def save(profile: Profile, env: Mapping[str, str] | None = None) -> Path:
    """Write the profile's file atomically. Returns where it is."""
    if (problem := name_problem(profile.name)) is not None:
        raise ConfigError([f"name '{profile.name}': {problem}"])
    _checked(profile, f"profile {profile.name}")
    path = path_for(profile.name, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(to_text(profile))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path


def remove(name: str, env: Mapping[str, str] | None = None) -> Path | None:
    """Delete your profile `name`. Returns the file removed, or None when there was none."""
    if not NAME.match(name):
        return None
    path = path_for(name, env)
    try:
        path.unlink()
    except FileNotFoundError:
        return None
    return path
