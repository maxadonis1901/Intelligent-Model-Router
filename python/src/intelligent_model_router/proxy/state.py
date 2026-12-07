"""What the proxy shares with the command line, as two small files in the state folder.

- `proxy-control.json` is written by `imr on`, `imr off`, `imr pin opus` and `imr unpin`, and read by the
  proxy before each new prompt, so a change applies from the next prompt without a restart.
- `proxy-status.json` is written by the proxy: whether it runs and where, the status line of each Claude
  Code session, and the last few decisions, for `imr status` and Claude Code's status line.

Neither file ever holds a prompt, a reply or a credential. Both are written whole and then moved into
place, so a reader never sees half a file, and are readable by the owner only.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import time
from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from intelligent_model_router.config import state_dir

CONTROL_FILE = "proxy-control.json"
STATUS_FILE = "proxy-status.json"
RECENT = 5  # decisions kept for `imr status`
SESSIONS = 50  # Claude Code sessions whose status line is kept

logger = logging.getLogger("intelligent_model_router")


@dataclass(frozen=True)
class Control:
    """The owner's switches. `enabled` False passes every request on unchanged."""

    enabled: bool = True
    pin: str | None = None


def control_path(env: Mapping[str, str] | None = None) -> Path:
    return state_dir(env) / CONTROL_FILE


def status_path(env: Mapping[str, str] | None = None) -> Path:
    return state_dir(env) / STATUS_FILE


def read_control(path: Path) -> Control:
    """The switches in `path`; the defaults (on, nothing pinned) if it is missing or unreadable."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Control()
    if not isinstance(data, dict):
        return Control()
    pin = data.get("pin")
    return Control(
        enabled=data.get("enabled") is not False, pin=pin if isinstance(pin, str) and pin else None
    )


def write_control(path: Path, control: Control) -> None:
    write_json(path, {"enabled": control.enabled, "pin": control.pin})


def write_json(path: Path, data: Any) -> None:
    """Write `data` to `path` as a whole: a temporary file in the same folder, then a rename."""
    folder = path.parent
    if not folder.is_dir():
        folder.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(folder, 0o700)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.write("\n")
        if os.name == "posix":
            os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class ControlWatcher:
    """Reads the control file again only when it changed, at most once every `every` seconds."""

    def __init__(self, path: Path, every: float = 1.0, clock=time.monotonic):
        self.path = path
        self.every = every
        self._clock = clock
        self._lock = threading.Lock()
        self._checked: float | None = None
        self._stamp: tuple[int, int] | None = None
        self._control = Control()

    def get(self) -> Control:
        with self._lock:
            now = self._clock()
            if self._checked is not None and now - self._checked < self.every:
                return self._control
            self._checked = now
            stamp = _stamp(self.path)
            if stamp != self._stamp:
                self._stamp = stamp
                self._control = read_control(self.path) if stamp else Control()
            return self._control


def _stamp(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


def status_line(route: Mapping[str, Any] | None, *, enabled: bool = True) -> str:
    """The line Claude Code's status bar shows: `imr · opus · hard 0.71 · debugging`.

    After a fallback the model reads `opus (fable unavailable)` or `opus (fable busy)`. In shadow mode
    the line starts `imr shadow` and names the model routing would have used.
    """
    if not enabled:
        return "imr off"
    if not route:
        return "imr · waiting for a prompt"
    model = str(route.get("model"))
    if route.get("fallback"):
        model = f"{model} ({route['fallback']})"
    elif route.get("pinned"):
        model = f"{model} (pinned)"
    parts = ["imr shadow" if route.get("shadow") else "imr", model]
    if route.get("level") is not None and route.get("score") is not None:
        parts.append(f"{route['level']} {route['score']:.2f}")
    if route.get("type"):
        parts.append(str(route["type"]).replace("_", " "))
    return " · ".join(parts)


class Status:
    """The proxy's status, kept in memory and written to the status file after each change."""

    def __init__(self, path: Path | None, *, port: int, upstream: str, clock=time.time):
        self.path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._sessions: dict[str, dict] = {}
        self._recent: deque[dict] = deque(maxlen=RECENT)
        self._base = {"pid": os.getpid(), "port": port, "upstream": upstream, "started": _iso(clock())}
        self._extra: dict[str, Any] = {}
        self._warned = False

    def decided(self, session: str | None, summary: Mapping[str, Any], *, enabled: bool = True) -> None:
        """A prompt was routed (or a reply fell back): update that session's line and the recent list."""
        with self._lock:
            entry = {**summary, "time": _iso(self._clock())}
            entry["line"] = status_line(entry, enabled=enabled)
            key = session or "-"
            self._sessions.pop(key, None)
            self._sessions[key] = entry
            while len(self._sessions) > SESSIONS:
                self._sessions.pop(next(iter(self._sessions)))
            if summary.get("route_id") and any(
                r.get("route_id") == summary["route_id"] for r in self._recent
            ):
                self._recent = deque(
                    (entry if r.get("route_id") == summary["route_id"] else r for r in self._recent),
                    maxlen=RECENT,
                )
            else:
                self._recent.append(entry)
            self._save()

    def note(self, **values: Any) -> None:
        """Other facts for `imr status` (whether the model is loaded, a settings problem, and so on)."""
        with self._lock:
            changed = any(self._extra.get(k) != v for k, v in values.items())
            self._extra.update(values)
            if changed:
                self._save()

    def snapshot(self) -> dict:
        with self._lock:
            return self._data()

    def line(self, session: str | None) -> str | None:
        with self._lock:
            entry = self._sessions.get(session or "-")
            return entry["line"] if entry else None

    def stopped(self) -> None:
        with self._lock:
            data = self._data()
            data["running"] = False
            self._write(data)

    def _data(self) -> dict:
        return {
            "running": True,
            **self._base,
            **self._extra,
            "sessions": dict(self._sessions),
            "recent": list(self._recent),
        }

    def _save(self) -> None:
        self._write(self._data())

    def _write(self, data: dict) -> None:
        if self.path is None:
            return
        try:
            write_json(self.path, data)
        except OSError as err:
            if not self._warned:
                self._warned = True
                logger.warning(
                    "the proxy status file %s cannot be written (%s); routing goes on", self.path, err
                )


def read_status(path: Path) -> dict | None:
    """The status file's content, or None if there is none. `running` may be stale after a crash."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _iso(t: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


__all__ = [
    "CONTROL_FILE",
    "STATUS_FILE",
    "Control",
    "ControlWatcher",
    "Status",
    "control_path",
    "read_control",
    "read_status",
    "status_line",
    "status_path",
    "write_control",
    "write_json",
]
