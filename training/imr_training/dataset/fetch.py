"""Fetch every source once into its own cache file (docs/SPEC.md, Step 1).

data/raw/<source>.jsonl holds the source's candidate records; data/raw/<source>.done.json is written
last, so a source counts as fetched only when both exist and its fetcher version is unchanged.
A rerun skips finished sources; `--refetch` forces one again.
"""

from __future__ import annotations

import json
import random
import time
from collections import Counter
from pathlib import Path

from ..labelling.store import read_jsonl, write_json_atomic, write_jsonl_atomic
from ..shared import REPO_ROOT, dataset_config
from .record import Record
from .sources import SOURCES, Source

RAW_DIR = REPO_ROOT / "data" / "raw"


def _paths(key: str, root: Path) -> tuple[Path, Path]:
    return root / f"{key}.jsonl", root / f"{key}.done.json"


def is_done(src: Source, root: Path = RAW_DIR) -> bool:
    data, done = _paths(src.key, root)
    if not (data.exists() and done.exists()):
        return False
    return json.loads(done.read_text()).get("version") == src.version


def fetch_one(src: Source, root: Path = RAW_DIR, *, force: bool = False) -> dict:
    data, done = _paths(src.key, root)
    if not force and is_done(src, root):
        return json.loads(done.read_text()) | {"skipped": True}
    started = time.time()
    rng = random.Random(f"{dataset_config()['seed']}:{src.key}")
    records = list(src.fetch(rng))
    for r in records:
        r.source = src.key
        r.licence = r.licence or src.licence
        r.extra.setdefault("republish", src.republish)
        if src.real_user:
            r.extra["real_user"] = True
        r.id = ""
        r.__post_init__()
    seen, unique = set(), []
    for r in records:
        if r.id not in seen:
            seen.add(r.id)
            unique.append(r)
    write_jsonl_atomic(data, [r.to_row() for r in unique])
    cells = Counter(f"{r.type_hint}/{r.level_hint}" for r in unique)
    info = {
        "source": src.key,
        "version": src.version,
        "records": len(unique),
        "cells": dict(sorted(cells.items())),
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seconds": round(time.time() - started, 1),
    }
    write_json_atomic(done, info)
    return info


def load(src: Source, root: Path = RAW_DIR) -> list[Record]:
    data, _ = _paths(src.key, root)
    return [Record(**row) for row in read_jsonl(data)]


def fetch_all(keys: list[str] | None = None, *, force: bool = False, root: Path = RAW_DIR) -> dict:
    root.mkdir(parents=True, exist_ok=True)
    out = {}
    for src in SOURCES:
        if keys and src.key not in keys:
            continue
        if not src.use:
            continue
        try:
            info = fetch_one(src, root, force=force)
        except Exception as e:  # one broken source must not stop the others; the build reports it
            info = {"source": src.key, "error": f"{type(e).__name__}: {str(e)[:300]}"}
        out[src.key] = info
        state = (
            "skipped" if info.get("skipped") else ("ERROR " + info["error"] if "error" in info else "fetched")
        )
        print(f"{src.key:28} {state:8} {info.get('records', '')}", flush=True)
    return out
