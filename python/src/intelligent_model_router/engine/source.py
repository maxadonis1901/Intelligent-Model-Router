"""Where the model comes from: a local folder, or Hugging Face at a pinned revision, cached.

The model is downloaded once into the Hugging Face cache (`~/.cache/huggingface`, or `HF_HOME`) and
read from there afterwards. If Hugging Face cannot be reached, a copy already in the cache is used, so
a laptop on a plane keeps working. Offline mode never touches the network.

Sign-in is Hugging Face's own: `hf auth login`, or `HF_TOKEN` in the environment. This module never
reads, prints or stores a token.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DEFAULT_REPO = "sherwinvishesh/intelligent-model-router-engine"
# The model this library version was tested against (test vectors in python/tests/vectors/).
DEFAULT_REVISION = "6b501eaae6ea2c76d48d43979a2fd02afebe3050"

# Every file the engine reads. A folder without all of them is not a usable model.
REQUIRED = (
    "model.safetensors",
    "rl_agent_config.json",
    "questions.json",
    "truncation.json",
    "output_map.json",
    "tokenizer/tokenizer.json",
    "encoder/config.json",
)
DOWNLOAD_PATTERNS = ["*.json", "model.safetensors", "tokenizer/*", "encoder/*"]


class ModelError(RuntimeError):
    """The model cannot be found, downloaded or read. The message says what to do."""


@dataclass(frozen=True)
class ModelSource:
    repo: str = DEFAULT_REPO
    revision: str = DEFAULT_REVISION
    path: str | None = None  # a local model folder; skips Hugging Face entirely
    offline: bool = False  # never contact the network; use the cache or `path` only
    cache_dir: str | None = None  # default: the Hugging Face cache

    @classmethod
    def from_config(cls, model_source: dict | None) -> ModelSource:
        m = model_source or {}
        revision = m.get("revision") or DEFAULT_REVISION
        return cls(
            repo=m.get("repo") or DEFAULT_REPO,
            revision=DEFAULT_REVISION if revision == "pinned" else revision,
            path=m.get("path") or None,
            offline=bool(m.get("offline", False)),
        )

    @property
    def label(self) -> str:
        return self.path if self.path else f"{self.repo}@{self.revision[:12]}"


def missing_files(folder: Path) -> list[str]:
    return [name for name in REQUIRED if not (folder / name).is_file()]


def check_folder(folder: Path, where: str) -> Path:
    if not folder.is_dir():
        raise ModelError(f"{where}: {folder} is not a folder")
    missing = missing_files(folder)
    if missing:
        raise ModelError(
            f"{where}: {folder} is not a complete model folder; missing {', '.join(missing)}. "
            f"Download it again with `imr download`."
        )
    return folder


def _download(source: ModelSource, *, local_only: bool, progress: bool) -> Path:
    from huggingface_hub import snapshot_download
    from huggingface_hub.utils.tqdm import (
        are_progress_bars_disabled,
        disable_progress_bars,
        enable_progress_bars,
    )

    from intelligent_model_router import __version__

    was_disabled = are_progress_bars_disabled()
    if not progress:
        disable_progress_bars()
    try:
        return Path(
            snapshot_download(
                repo_id=source.repo,
                revision=source.revision,
                cache_dir=source.cache_dir,
                allow_patterns=DOWNLOAD_PATTERNS,
                local_files_only=local_only,
                library_name="intelligent-model-router",
                library_version=__version__,
            )
        )
    finally:
        if not progress and not was_disabled:
            enable_progress_bars()


def _explain(err: Exception, source: ModelSource) -> str:
    from huggingface_hub.errors import (
        GatedRepoError,
        LocalEntryNotFoundError,
        RepositoryNotFoundError,
        RevisionNotFoundError,
    )

    if isinstance(err, GatedRepoError):
        return (
            f"The model {source.repo} needs you to accept its terms on Hugging Face first: open "
            f"https://huggingface.co/{source.repo} while signed in."
        )
    if isinstance(err, RepositoryNotFoundError):
        return (
            f"Could not open the model {source.repo} on Hugging Face. Either the name is wrong or the "
            f"model is private: sign in with `hf auth login` (or set HF_TOKEN) as an account that can "
            f"see it."
        )
    if isinstance(err, RevisionNotFoundError):
        return f"The model {source.repo} has no revision '{source.revision}'. Check model_source.revision."
    if isinstance(err, LocalEntryNotFoundError):
        return (
            f"The model {source.label} is not downloaded yet and offline mode is on. Run `imr download` "
            f"once while online, or point model_source.path at a model folder."
        )
    return f"Could not download the model {source.label} ({type(err).__name__}: {err})"


def is_commit(revision: str) -> bool:
    """Whether `revision` names one commit (40 hex digits), which never changes, rather than a branch."""
    return len(revision) == 40 and all(c in "0123456789abcdef" for c in revision)


def resolve(source: ModelSource, *, progress: bool = True) -> Path:
    """The local folder holding the model, downloading it first if needed.

    A commit already downloaded whole is used as it is, without asking Hugging Face: a commit never
    changes, so starting needs no network. A branch is asked for online, since it moves.
    """
    if source.path:
        return check_folder(Path(source.path).expanduser(), "model_source.path")
    if is_commit(source.revision) and (cached := is_cached(source)) is not None:
        return cached
    from huggingface_hub.errors import GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError

    try:
        folder = _download(source, local_only=source.offline, progress=progress)
    except (GatedRepoError, RepositoryNotFoundError, RevisionNotFoundError) as err:
        raise ModelError(_explain(err, source)) from err
    except Exception as err:  # network trouble: a cached copy still works
        if source.offline:
            raise ModelError(_explain(err, source)) from err
        try:
            folder = _download(source, local_only=True, progress=False)
        except Exception:
            raise ModelError(
                _explain(err, source) + ". Check your connection; once it is downloaded it works offline."
            ) from err
    return check_folder(folder, source.label)


def is_cached(source: ModelSource) -> Path | None:
    """The cached model folder if it is already complete, without any network use."""
    if source.path:
        p = Path(source.path).expanduser()
        return p if p.is_dir() and not missing_files(p) else None
    try:
        folder = _download(source, local_only=True, progress=False)
    except Exception:
        return None
    return folder if not missing_files(folder) else None


@dataclass(frozen=True)
class ModelFiles:
    """The small files that tell the engine how to ask the model and read its answers."""

    folder: Path
    questions: dict
    budget: int
    ellipsis: str

    @property
    def type_names(self) -> list[str]:
        return list(self.questions["type"]["criteria"])

    @property
    def levels(self) -> int:
        return len(self.questions["complexity"]["criteria"])

    @classmethod
    def read(cls, folder: Path) -> ModelFiles:
        try:
            questions = json.loads((folder / "questions.json").read_text(encoding="utf-8"))
            cut = json.loads((folder / "truncation.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise ModelError(f"{folder}: cannot read the model's settings ({err})") from err
        try:
            if questions["type"]["type"] != "choice" or questions["complexity"]["type"] != "score":
                raise KeyError("question kinds")
            if cut["rule"] != "keep_ends":
                raise ModelError(f"{folder}: unknown cutting rule '{cut['rule']}'; update the library")
            files = cls(folder, questions, int(cut["budget_tokens"]), str(cut["ellipsis"]))
            if files.levels < 2 or not files.type_names:
                raise KeyError("criteria")
        except (KeyError, TypeError, ValueError) as err:
            raise ModelError(
                f"{folder}: questions.json or truncation.json is not as expected ({err})"
            ) from err
        return files
