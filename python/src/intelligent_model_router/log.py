"""The decision log: one line of JSON per routed prompt, for `imr why` and `imr report`.

Off by default; turn it on with `"log": {"enabled": true}` or IMR_LOG=1. Each line holds the decision's
id, time, model, reason and scores, and the prompt's length, never its text unless `"prompts": true`.
The file is readable by you only. When it passes 20 MB it is moved to `decisions.1.jsonl` (replacing
the one before), so the log never holds more than about 40 MB.

    log = DecisionLog.from_config(load_config())
    for record in log.records():
        ...
    log.find("3fa9")       # a decision by its id or the start of it, as `imr why 3fa9` does
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from intelligent_model_router.config import LoadedConfig, state_dir

if TYPE_CHECKING:
    from intelligent_model_router.router import Route

LOG_FORMAT = 1
MAX_BYTES = 20_000_000
FILE_NAME = "decisions.jsonl"

logger = logging.getLogger("intelligent_model_router")


class DecisionLog:
    """Appends decisions to a JSON Lines file. Writing never raises: a log that cannot be written is
    reported once through the `intelligent_model_router` logger, and routing goes on.
    """

    def __init__(self, path: str | Path, *, prompts: bool = False, max_bytes: int = MAX_BYTES):
        self.path = Path(path).expanduser()
        self.prompts = prompts
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._warned = False

    @classmethod
    def from_config(cls, config: LoadedConfig, env: Mapping[str, str] | None = None) -> DecisionLog | None:
        """The log the config asks for, or None when it is off."""
        settings = config["log"]
        if not settings["enabled"]:
            return None
        return cls(settings["path"] or default_path(env), prompts=settings["prompts"])

    @property
    def old_path(self) -> Path:
        return self.path.with_name(f"{self.path.stem}.1{self.path.suffix}")

    # ------------------------------------------------------------------------------- writing

    def write(self, route: Route, text: str | None = None) -> None:
        """Add one decision. The prompt's text is kept only if this log keeps prompts."""
        record: dict[str, Any] = {"v": LOG_FORMAT, "kind": "decision", "time": _now(), **route.as_dict()}
        if text is not None:
            record["prompt_chars"] = len(text)
            if self.prompts:
                record["prompt"] = text
        self.add(record)

    def add(self, record: Mapping[str, Any]) -> None:
        """Add any record (for example a reply's usage, tied to a decision by its id)."""
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        try:
            with self._lock:
                self._open_dir()
                if self.path.exists() and self.path.stat().st_size + len(line) > self.max_bytes:
                    os.replace(self.path, self.old_path)
                # One write per line in append mode, so lines from several processes do not interleave.
                fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
                try:
                    os.write(fd, line.encode("utf-8"))
                finally:
                    os.close(fd)
        except OSError as err:
            if not self._warned:
                self._warned = True
                logger.warning("the decision log %s cannot be written (%s); routing goes on", self.path, err)

    def _open_dir(self) -> None:
        folder = self.path.parent
        if not folder.is_dir():
            folder.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                os.chmod(folder, 0o700)

    # ------------------------------------------------------------------------------- reading

    def records(self, kind: str | None = "decision") -> Iterator[dict]:
        """Every record, oldest first (the moved-aside file, then the current one). Lines that are not
        valid JSON (say, from a crash mid-write) are skipped.
        """
        for path in (self.old_path, self.path):
            try:
                handle = path.open(encoding="utf-8")
            except FileNotFoundError:
                continue
            with handle:
                for line in handle:
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(record, dict) and (kind is None or record.get("kind") == kind):
                        yield record

    def find(self, id: str) -> dict | None:
        """The decision with this id, or the only one whose id starts with it (at least 4 characters).

        Raises ValueError when the start is too short or matches more than one decision.
        """
        id = id.strip().lower()
        if len(id) < 4:
            raise ValueError("give at least the first 4 characters of the id")
        found = [r for r in self.records() if str(r.get("id", "")).startswith(id)]
        exact = [r for r in found if r.get("id") == id]
        if exact:
            return exact[-1]
        if len({r.get("id") for r in found}) > 1:
            raise ValueError(f"'{id}' matches {len(found)} decisions; give more of the id")
        return found[-1] if found else None


def default_path(env: Mapping[str, str] | None = None) -> Path:
    return state_dir(env) / FILE_NAME


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
