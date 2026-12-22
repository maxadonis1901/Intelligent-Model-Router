"""What Codex adds to a conversation, told apart from what the person typed.

Codex sends its own notes as user messages: the project's AGENTS.md, the folder and shell it works in, a
turn that was stopped. Routed as prompts, they would be scored in place of the real one. Each has a fixed
start and end (openai/codex, codex-rs/core/src/context, read 2026-12-22), so it can be known for certain.

Two of its texts are not notes but work of its own: the request to summarise a long conversation
(a compaction), and the summary the conversation goes on from. Neither is a prompt; both keep the
model the task has.
"""

from __future__ import annotations

from typing import Literal

Kind = Literal["typed", "note", "compaction"]

_TAGS = (
    "user_instructions",
    "environment_context",
    "environments_instructions",
    "apps_instructions",
    "catalog_apps_instructions",
    "skills_instructions",
    "plugins_instructions",
    "tools",
    "collaboration_mode",
    "multi_agent_mode",
    "realtime_conversation",
    "context_window",
    "context_window_guidance",
    "turn_aborted",
    "subagent_notification",
    "user_shell_command",
)
_NOTES = (
    ("# AGENTS.md instructions", "</INSTRUCTIONS>"),
    *((f"<{tag}>", f"</{tag}>") for tag in _TAGS),
)
_WARNINGS = (
    "Warning: The maximum number of unified exec processes you can keep open is",
    "Warning: apply_patch was requested via ",
    "Warning: Your account was flagged for potentially high-risk cyber activity",
)
_COMPACTION = (
    "You are performing a CONTEXT CHECKPOINT COMPACTION.",
    "Another language model started to solve this problem and produced a summary of its thinking process.",
)
# The IDE extension puts the open files and the selection before the prompt, under this heading.
_REQUEST = "## My request for Codex:"


def is_note(text: str) -> bool:
    """Whether Codex wrote `text` itself, as context for the model."""
    text = text.strip()
    if text.startswith(_WARNINGS):
        return True
    return any(text.startswith(start) and text.endswith(end) for start, end in _NOTES)


def read(parts: list[str]) -> tuple[Kind, str | None]:
    """What a user message made of `parts` is, and the text the person typed in it."""
    left = [p for p in parts if not is_note(p)]
    if parts and not left:
        return "note", None
    if any(p.lstrip().startswith(_COMPACTION) for p in left):
        return "compaction", None
    text = "\n\n".join(p.strip() for p in left if p.strip())
    _, heading, request = text.partition(_REQUEST)
    if heading and request.strip():
        text = request.strip()
    return "typed", text or None


__all__ = ["Kind", "is_note", "read"]
