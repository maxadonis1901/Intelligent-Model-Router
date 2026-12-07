"""Server-sent events from the Messages API, read as they pass through, without changing a byte.

The proxy reads the stream only to learn two things: whether the first event is an error (then it can
still try the next model, since nothing has reached Claude Code yet), and the reply's token usage (so the
conversation knows what is cached).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

MAX_EVENT_BYTES = 1_000_000  # an event larger than this is passed on but not read


@dataclass(frozen=True)
class Event:
    name: str
    data: str

    def json(self) -> Any:
        try:
            return json.loads(self.data)
        except ValueError:
            return None


class EventReader:
    """Splits a byte stream into events as bytes arrive. Bytes are never held back from the caller."""

    def __init__(self) -> None:
        self._buffer = b""
        self._skipping = False

    def feed(self, chunk: bytes) -> list[Event]:
        self._buffer += chunk
        events = []
        while True:
            end, size = _boundary(self._buffer)
            if end < 0:
                break
            raw, self._buffer = self._buffer[:end], self._buffer[end + size :]
            if self._skipping:
                self._skipping = False
                continue
            event = _parse(raw)
            if event is not None:
                events.append(event)
        if len(self._buffer) > MAX_EVENT_BYTES:
            self._buffer, self._skipping = b"", True
        return events


def _boundary(buffer: bytes) -> tuple[int, int]:
    found = [(i, len(sep)) for sep in (b"\n\n", b"\r\n\r\n", b"\r\r") if (i := buffer.find(sep)) >= 0]
    return min(found) if found else (-1, 0)


def _parse(raw: bytes) -> Event | None:
    name, data = "message", []
    for line in raw.decode("utf-8", "replace").splitlines():
        if not line or line.startswith(":"):
            continue
        key, _, value = line.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if key == "event":
            name = value
        elif key == "data":
            data.append(value)
    if not data and name == "message":
        return None
    return Event(name, "\n".join(data))


@dataclass
class Usage:
    """Token counts of one reply, from `message_start` and `message_delta` (or a whole JSON reply)."""

    counts: dict[str, int] = field(default_factory=dict)
    model: str | None = None
    done: bool = False

    def see(self, event: Event) -> None:
        if event.name not in ("message_start", "message_delta", "message_stop"):
            return
        if event.name == "message_stop":
            self.done = True
            return
        data = event.json()
        if not isinstance(data, dict):
            return
        if event.name == "message_start":
            message = data.get("message") or {}
            self.model = message.get("model") or self.model
            self._add(message.get("usage"))
        else:
            self._add(data.get("usage"))

    def see_reply(self, reply: Any) -> None:
        if isinstance(reply, dict) and reply.get("type") == "message":
            self.model = reply.get("model") or self.model
            self._add(reply.get("usage"))
            self.done = True

    def _add(self, usage: Any) -> None:
        if not isinstance(usage, dict):
            return
        for key, value in usage.items():
            if isinstance(value, int) and not isinstance(value, bool):
                self.counts[key] = value

    def __bool__(self) -> bool:
        return bool(self.counts)


__all__ = ["Event", "EventReader", "Usage"]
