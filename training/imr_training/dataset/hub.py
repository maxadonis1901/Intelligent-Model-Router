"""Read Hugging Face dataset parquet files over HTTP, only the columns asked for.

The Hub cache lives inside the repo (data/cache/hf), never in the user's home folder.
Datasets without native parquet are read from the Hub's converted branch (refs/convert/parquet).
Big sources are read in two passes: cheap columns for every row (`scan`), then the heavy text
columns only for the rows chosen (`read_columns`).

Reads are anonymous. A gated dataset is read inside `signed_in(repo)`, which uses HF_TOKEN from .env
for that block only. The token is never printed or written anywhere.
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from ..shared import REPO_ROOT

os.environ.setdefault("HF_HOME", str(REPO_ROOT / "data" / "cache" / "hf"))

import pyarrow.parquet as pq  # noqa: E402
from huggingface_hub import HfFileSystem  # noqa: E402
from huggingface_hub.errors import HfHubHTTPError  # noqa: E402

CONVERTED = "refs%2Fconvert%2Fparquet"
BLOCK = 4 * 1024 * 1024
_fs: HfFileSystem | None = None


def fs() -> HfFileSystem:
    global _fs
    if _fs is None:
        _fs = HfFileSystem()
    return _fs


def repo_url(repo: str) -> str:
    return f"https://huggingface.co/datasets/{repo}"


class GatedAccess(RuntimeError):
    """A gated dataset could not be read: no token in .env, or its terms are not accepted yet."""


def _load_env() -> None:
    """Read .env into the environment. Values already set win; nothing is printed."""
    from dotenv import load_dotenv

    load_dotenv(REPO_ROOT / ".env", override=False)


@contextmanager
def signed_in(repo: str) -> Iterator[None]:
    """Read a gated dataset as the owner, with HF_TOKEN from .env. Reads outside the block stay anonymous."""
    global _fs
    how = (
        f"Open {repo_url(repo)} while logged in and accept its terms, then put a read token "
        "(https://huggingface.co/settings/tokens) in .env as HF_TOKEN=..."
    )
    _load_env()
    token = os.environ.get("HF_TOKEN", "").strip()
    if not token:
        raise GatedAccess(f"{repo} is gated and HF_TOKEN is not set. {how}")
    anonymous, _fs = fs(), HfFileSystem(token=token)
    try:
        yield
    except (HfHubHTTPError, PermissionError, FileNotFoundError) as e:
        # the Hub answers "not found" for a gated repo it will not show; the cause may quote the request
        raise GatedAccess(f"Hugging Face refused {repo} ({type(e).__name__}). {how}") from None
    finally:
        _fs = anonymous


def files(repo: str, pattern: str = "**/*.parquet", revision: str | None = CONVERTED) -> list[str]:
    """Parquet paths in a dataset repo matching a glob relative to the repo root, sorted."""
    base = f"datasets/{repo}" + (f"@{revision}" if revision else "")
    found = sorted(p for p in fs().glob(f"{base}/{pattern}") if p.endswith(".parquet"))
    if not found:
        raise FileNotFoundError(f"no parquet files match {base}/{pattern}")
    return found


def scan(paths: Iterable[str], columns: list[str], *, limit: int | None = None) -> Iterator[dict]:
    """Yield every row with the given columns (missing ones skipped), tagged with where it lives."""
    n = 0
    for path in paths:
        with fs().open(path, block_size=BLOCK) as f:
            pf = pq.ParquetFile(f)
            names = set(pf.schema_arrow.names)
            cols = [c for c in columns if c in names]
            for g in range(pf.num_row_groups):
                for i, r in enumerate(pf.read_row_group(g, columns=cols).to_pylist()):
                    r["_loc"] = (path, g, i)
                    yield r
                    n += 1
                    if limit is not None and n >= limit:
                        return


def read_columns(rows: list[dict], columns: list[str]) -> list[dict]:
    """Add the given columns to rows returned by `scan`, reading only their row groups."""
    wanted: dict[str, dict[int, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        path, g, _ = r["_loc"]
        wanted[path][g].append(r)
    for path in sorted(wanted):
        with fs().open(path, block_size=BLOCK) as f:
            pf = pq.ParquetFile(f)
            cols = [c for c in columns if c in set(pf.schema_arrow.names)]
            for g in sorted(wanted[path]):
                table = pf.read_row_group(g, columns=cols).to_pylist()
                for r in wanted[path][g]:
                    r.update(table[r["_loc"][2]])
    return rows


def read_all(repo: str, pattern: str, columns: list[str] | None = None, **kw) -> list[dict]:
    """Every row of the matching files (for small sources)."""
    out = []
    for path in files(repo, pattern, **kw):
        with fs().open(path, block_size=BLOCK) as f:
            pf = pq.ParquetFile(f)
            cols = None if columns is None else [c for c in columns if c in set(pf.schema_arrow.names)]
            for r in pf.read(columns=cols).to_pylist():
                r["_file"] = path.split("/", 3)[-1]
                out.append(r)
    return out


REV = "refs/convert/parquet"


def names(repo: str, pattern: str, revision: str) -> list[str]:
    """File names in a dataset repo at one revision that match a glob, relative to the repo root, sorted."""
    base = f"datasets/{repo}@{revision}"
    found = sorted(p.split("/", 3)[-1] for p in fs().glob(f"{base}/{pattern}"))
    if not found:
        raise FileNotFoundError(f"no files match {base}/{pattern}")
    return found


def download(repo: str, filename: str, revision: str = REV) -> str | None:
    """Download one file of a dataset repo into the repo-local cache; None if it does not exist."""
    from huggingface_hub import hf_hub_download
    from huggingface_hub.errors import EntryNotFoundError, RemoteEntryNotFoundError

    try:
        return hf_hub_download(repo, filename, repo_type="dataset", revision=revision)
    except (EntryNotFoundError, RemoteEntryNotFoundError):
        return None


def jsonl(repo: str, filename: str, revision: str) -> Iterator[dict]:
    """The rows of one JSON-lines file, read a line at a time: a file of sessions can be gigabytes."""
    path = download(repo, filename, revision)
    if path is None:
        raise FileNotFoundError(f"{repo} has no {filename} at {revision}")
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def table(repo: str, filename: str, columns: list[str] | None = None, revision: str = REV) -> list[dict]:
    """All rows of one parquet file (downloaded once, then read locally). Missing file: no rows."""
    path = download(repo, filename, revision)
    if path is None:
        return []
    pf = pq.ParquetFile(path)
    cols = None if columns is None else [c for c in columns if c in set(pf.schema_arrow.names)]
    return pf.read(columns=cols).to_pylist()


def label_names(repo: str, filename: str, column: str, revision: str = REV) -> list[str]:
    """The names behind a numbered label column, read from the file's own Hugging Face metadata."""
    features = json.loads(pq.read_schema(download(repo, filename, revision)).metadata[b"huggingface"])
    return features["info"]["features"][column]["names"]


def numbered(repo: str, folder: str, columns: list[str] | None = None, most: int = 20) -> list[dict]:
    """Rows of folder/0000.parquet, 0001.parquet, ... until one is missing (converted-branch layout)."""
    out: list[dict] = []
    for i in range(most):
        rows = table(repo, f"{folder}/{i:04d}.parquet", columns)
        if not rows:
            break
        out += rows
    return out


def remote(repo: str, filename: str, revision: str = REV) -> str:
    """An HfFileSystem path for range reads of a big file."""
    return f"datasets/{repo}@{revision.replace('/', '%2F')}/{filename}"
