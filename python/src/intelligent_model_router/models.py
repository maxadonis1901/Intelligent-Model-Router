"""The models a config can name: short names, API ids, ranks, context sizes, prices.

The shipped list (data/models.json) knows `haiku`, `sonnet`, `opus` and `fable`. A config's `models`
setting adds entries or changes fields of shipped ones. Any other name is passed to the API as it is,
so a new model works the day it ships, before the list knows it.

Ranks order models for "at least" and "at most". A model in your tiers is ranked by its place there; a
model that is not is placed among them by its rank in the list. A model with neither has no rank.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Any

PRICE_FIELDS = ("input", "output", "cache_read", "cache_write")


UPDATE_FILE = "models.json"  # in the state folder, written by `imr models update`


@cache
def bundled() -> dict[str, Any]:
    """The model list that came with the package, parsed once."""
    text = resources.files("intelligent_model_router").joinpath("data", "models.json").read_text("utf-8")
    return json.loads(text)


def shipped(env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The model list in use: a fetched one (`imr models update`) if it is newer and usable, else bundled.

    A fetched list that is broken or older than the package's is ignored, so upgrading the package
    always wins over a stale download and a bad download can never stop the router.
    """
    path = update_path(env)
    try:
        info = path.stat()
    except OSError:
        return bundled()
    fetched = _read_update(str(path), (info.st_mtime_ns, info.st_size, info.st_ino))
    if fetched is not None and fetched["updated"] > bundled()["updated"]:
        return fetched
    return bundled()


def update_path(env: Mapping[str, str] | None = None) -> Path:
    from intelligent_model_router.config import state_dir  # config imports this module

    return state_dir(env) / UPDATE_FILE


@cache
def _read_update(path: str, _stamp: tuple[int, int, int]) -> dict[str, Any] | None:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if not list_problems(data) else None


def list_problems(data: Any) -> list[str]:
    """Why a fetched model list cannot be used; empty when it can."""
    if not isinstance(data, dict):
        return ["not a JSON object"]
    out = []
    updated = data.get("updated")
    if not isinstance(updated, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", updated):
        out.append("'updated' must be a date like 2026-12-07")
    models = data.get("models")
    if not isinstance(models, dict) or not models:
        return [*out, "'models' must be a non-empty object"]
    for name in bundled()["models"]:
        if name not in models:
            out.append(f"it drops '{name}', which the profiles use")
    for name, entry in models.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"]:
            out.append(f"models.{name}: needs an 'id'")
            continue
        price = entry.get("price")
        if price is not None and not (
            isinstance(price, dict) and all(_num(price.get(k)) is not None for k in ("input", "output"))
        ):
            out.append(f"models.{name}.price: needs numbers for 'input' and 'output'")
        if entry.get("rank") is not None and _num(entry["rank"]) is None:
            out.append(f"models.{name}.rank: must be a number")
    return out


# ------------------------------------------------------------------- newer versions of a family

SEEN_FILE = "models-seen.json"  # in the state folder: the newest version of each family seen answering
_VERSIONED = re.compile(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-(\d{8}))?")


def version_of(model_id: str) -> tuple[str, tuple[int, int]] | None:
    """The family and version of a Claude model id: claude-opus-5-5 -> ("opus", (5, 5)); else None."""
    m = _VERSIONED.fullmatch(model_id or "")
    if m is None:
        return None
    return m.group(1), (int(m.group(2)), int(m.group(3) or 0))


def is_newer(model_id: str, than: str) -> bool:
    """Whether `model_id` is a later version of the same family as `than` (claude-opus-5-6 > -5-5)."""
    a, b = version_of(model_id), version_of(than)
    return a is not None and b is not None and a[0] == b[0] and a[1] > b[1]


def seen_path(env: Mapping[str, str] | None = None) -> Path:
    from intelligent_model_router.config import state_dir

    return state_dir(env) / SEEN_FILE


def seen(env: Mapping[str, str] | None = None) -> dict[str, dict[str, str]]:
    """The newer versions learned so far: {family: {"id": ..., "seen": date}}."""
    path = seen_path(env)
    try:
        info = path.stat()
    except OSError:
        return {}
    # Size and inode too: two writes in one tick of a coarse clock (Windows) share a time.
    return dict(_read_seen(str(path), (info.st_mtime_ns, info.st_size, info.st_ino)))


@cache
def _read_seen(path: str, _stamp: tuple[int, int, int]) -> dict[str, dict[str, str]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        k: {"id": v["id"], "seen": str(v.get("seen", ""))}
        for k, v in data.items()
        if isinstance(v, dict) and isinstance(v.get("id"), str) and version_of(v["id"]) is not None
    }


def learn(model_id: str, env: Mapping[str, str] | None = None, *, today: str | None = None) -> str | None:
    """Remember `model_id` as its family's model if it is a newer version than the one in use.

    Called with the id of a model that just answered a request unchanged, so the account can use it.
    Only families the list knows are learned: a new family (a new name) comes with a library update.
    Returns the family when something was learned, else None.
    """
    found = version_of(model_id)
    if found is None:
        return None
    family = found[0]
    listed = shipped(env)["models"].get(family)
    if listed is None or not is_newer(model_id, listed["id"]):
        return None
    known = seen(env)
    if family in known and not is_newer(model_id, known[family]["id"]):
        return None
    import datetime as _dt

    known[family] = {"id": model_id, "seen": today or _dt.date.today().isoformat()}
    _write_seen(known, env)
    return family


def forget(model_id: str, env: Mapping[str, str] | None = None) -> str | None:
    """Forget `model_id` as a learned version: the account it answered for is not the one in use now (or
    a preview ended). Its family goes back to the listed version. Returns the family, or None."""
    found = version_of(model_id)
    known = seen(env)
    if found is None or known.get(found[0], {}).get("id") != model_id:
        return None
    del known[found[0]]
    _write_seen(known, env)
    return found[0]


def _write_seen(known: dict, env: Mapping[str, str] | None) -> None:
    import tempfile

    path = seen_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A file of its own for each write: two requests may learn at the same moment.
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(json.dumps(known, indent=2) + "\n")
        os.replace(tmp, path)
        _read_seen.cache_clear()
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _with_seen(raw: dict[str, dict], env: Mapping[str, str] | None = None) -> dict[str, dict]:
    """The list with each family's newest seen version in place of the listed one."""
    for family, entry in seen(env).items():
        listed = raw.get(family)
        if listed is None or not listed.get("id") or not is_newer(entry["id"], listed["id"]):
            continue
        raw[family] = {
            **listed,
            "id": entry["id"],
            "label": _relabel(listed.get("label"), listed["id"], entry["id"]),
            "seen": entry["seen"],
            "listed_id": listed["id"],
        }
    return raw


def _relabel(label: str | None, old_id: str, new_id: str) -> str:
    old, new = version_of(old_id), version_of(new_id)
    if not label or old is None or new is None:
        return new_id

    def text(v: tuple[int, int]) -> str:
        return f"{v[0]}.{v[1]}" if v[1] else str(v[0])

    return label.replace(text(old[1]), text(new[1])) if text(old[1]) in label else new_id


def install_update(data: Any, env: Mapping[str, str] | None = None) -> bool:
    """Save a fetched list if it is usable and newer than the one in use. True when it was saved.

    Raises ValueError naming what is wrong with an unusable list.
    """
    problems = list_problems(data)
    if problems:
        raise ValueError("; ".join(problems))
    if data["updated"] <= shipped(env)["updated"]:
        return False
    path = update_path(env)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. `long` holds the prices for prompts above `long_above` tokens."""

    input: float
    output: float
    cache_read: float | None = None
    cache_write: float | None = None
    long_above: int | None = None
    long: Price | None = None

    @classmethod
    def read(cls, data: Mapping[str, Any]) -> Price:
        long = data.get("long")
        long_price = None
        if long:
            long_price = cls(
                input=float(long.get("input", data["input"])),
                output=float(long.get("output", data["output"])),
                cache_read=_num(long.get("cache_read", data.get("cache_read"))),
                cache_write=_num(long.get("cache_write", data.get("cache_write"))),
            )
        return cls(
            input=float(data["input"]),
            output=float(data["output"]),
            cache_read=_num(data.get("cache_read")),
            cache_write=_num(data.get("cache_write")),
            long_above=int(long["above"]) if long else None,
            long=long_price,
        )

    def for_prompt(self, prompt_tokens: int) -> Price:
        """The prices that apply to a prompt of this many tokens."""
        if self.long is not None and self.long_above is not None and prompt_tokens > self.long_above:
            return self.long
        return self

    def cost(
        self, input_tokens: int = 0, output_tokens: int = 0, cache_read: int = 0, cache_write: int = 0
    ) -> float:
        """Dollars for one request. Input tokens here are the uncached ones only."""
        p = self.for_prompt(input_tokens + cache_read + cache_write)
        read = p.cache_read if p.cache_read is not None else p.input
        write = p.cache_write if p.cache_write is not None else p.input
        total = input_tokens * p.input + output_tokens * p.output + cache_read * read + cache_write * write
        return total / 1_000_000


def _num(value: Any) -> float | None:
    return None if value is None else float(value)


@dataclass(frozen=True)
class ModelInfo:
    """One model. `known` is False for a name that is in no list: its id is the name itself."""

    name: str
    id: str
    label: str
    rank: float | None = None
    context: int | None = None
    effort: str | None = None
    price: Price | None = None
    known: bool = True
    seen: str | None = None  # the date a newer version than the list's was seen answering
    listed_id: str | None = None  # then, the list's own id for this family
    own_id: bool = False  # the id is one you set (models.NAME.id): it is sent whatever the tool asks for


class ModelTable:
    """The shipped list with a config's `models` setting on top. `get` never fails."""

    def __init__(self, entries: Mapping[str, ModelInfo]):
        self._entries = dict(entries)

    @classmethod
    def build(cls, overrides: Mapping[str, Any] | None = None) -> ModelTable:
        """The table for a config's `models` setting. Raises ValueError listing what is incomplete."""
        table, problems = cls.build_checked(overrides)
        if problems:
            raise ValueError("; ".join(problems))
        return table

    @classmethod
    def build_checked(cls, overrides: Mapping[str, Any] | None = None) -> tuple[ModelTable, list[str]]:
        listed: dict[str, dict] = {k: dict(v) for k, v in shipped()["models"].items()}
        raw = _with_seen(dict(listed))
        for name, change in (overrides or {}).items():
            if change is None:
                raw.pop(name, None)
            else:
                # Your own id wins over a version seen answering, and starts from the list's entry.
                merged = dict((listed if "id" in change else raw).get(name, {}))
                merged.update(change)
                merged["own_id"] = "id" in change
                raw[name] = merged
        entries, problems = {}, []
        for name, data in raw.items():
            if not data.get("id"):
                problems.append(f"models.{name}: needs an 'id', the model id sent to the API")
                continue
            price = data.get("price")
            if price is not None and not {"input", "output"} <= set(price):
                problems.append(f"models.{name}.price: needs both 'input' and 'output'")
                price = None
            entries[name] = ModelInfo(
                name=name,
                id=data["id"],
                label=data.get("label") or data["id"],
                rank=_num(data.get("rank")),
                context=int(data["context"]) if data.get("context") is not None else None,
                effort=data.get("effort"),
                price=Price.read(price) if price is not None else None,
                seen=data.get("seen"),
                listed_id=data.get("listed_id"),
                own_id=bool(data.get("own_id")),
            )
        return cls(entries), problems

    def family(self, model_id: str) -> str | None:
        """The short name of the family a Claude model id belongs to (claude-opus-9-1 -> opus), if listed."""
        found = version_of(model_id)
        return found[0] if found is not None and found[0] in self._entries else None

    def get(self, name: str) -> ModelInfo:
        if name in self._entries:
            return self._entries[name]
        by_id = next((m for m in self._entries.values() if m.id == name), None)
        if by_id is not None:
            return by_id
        return ModelInfo(name=name, id=name, label=name, known=False)

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def names(self) -> list[str]:
        """Short names, weakest first; entries without a rank last, in list order."""
        ranked = sorted((m for m in self._entries.values() if m.rank is not None), key=_rank)
        return [m.name for m in ranked] + [m.name for m in self._entries.values() if m.rank is None]

    def ladder(self, tier_models: Iterable[str], others: Iterable[str] = ()) -> tuple[str, ...]:
        """Models from weakest to strongest: the tiers' order, with ranked `others` placed among them.

        A model in `others` that the tiers do not hold goes just below the first model ranked above it
        (or last, if none is). So a tier model with no rank, such as a local model, counts as weaker than
        a ranked model placed after it: "security at least sonnet" then never lets it take security
        prompts. A model with no rank that is not in the tiers is left out.
        """
        out: list[str] = []
        for m in tier_models:
            if m not in out:
                out.append(m)
        extra = sorted(
            {self.get(m) for m in others if m not in out and self.get(m).rank is not None}, key=_rank
        )
        for info in extra:
            rank = _rank(info)
            above = [i for i, name in enumerate(out) if (r := self.get(name).rank) is not None and r > rank]
            out.insert(above[0] if above else len(out), info.name)
        return tuple(out)


def _rank(info: ModelInfo) -> float:
    return info.rank if info.rank is not None else float("-inf")
