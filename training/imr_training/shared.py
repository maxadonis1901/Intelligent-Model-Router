"""Access to the repo-wide shared files: project.json and schema/types.json.

Every component reads the type list from schema/types.json through here, never from a copy.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
PROJECT_FILE = REPO_ROOT / "project.json"


@lru_cache(maxsize=1)
def project() -> dict:
    return json.loads(PROJECT_FILE.read_text(encoding="utf-8"))


def load_env() -> None:
    """Read .env (API keys, spend caps) into the environment. Values already set win, and nothing
    is printed. A command calls this as it starts; nothing reads .env on import."""
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env", override=False)


@lru_cache(maxsize=1)
def _types_doc() -> dict:
    return json.loads((REPO_ROOT / project()["types_file"]).read_text(encoding="utf-8"))


def type_names() -> list[str]:
    """All 24 type names, in the fixed label order."""
    return [t["name"] for t in _types_doc()["types"]]


def type_descriptions() -> dict[str, str]:
    return {t["name"]: t["description"] for t in _types_doc()["types"]}


def grid_types() -> list[str]:
    """The 23 named types the dataset grid samples (every type except `other`)."""
    return [t for t in type_names() if t != "other"]


def levels() -> list[str]:
    return list(project()["levels"].keys())


def dataset_config() -> dict:
    return project()["dataset"]


def band_for(score: float) -> str:
    """The rubric band name for a complexity in [0, 1]."""
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"complexity must be in [0, 1], got {score}")
    for band in project()["complexity_bands"]:
        if score <= band["upto"]:
            return band["name"]
    raise AssertionError("bands must end at 1.0")
