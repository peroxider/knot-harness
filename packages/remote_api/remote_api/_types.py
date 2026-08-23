"""Minimal message and content-block types for the remote API plugin.

These mirror the clawcodex_ext.types hierarchy but are self-contained
so the remote_api plugin has zero clawcodex imports.

Ported from ``clawcodex_ext/types/messages.py`` and ``clawcodex_ext/types/content_blocks.py``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ── Content Blocks ──


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ImageBlock:
    source: dict[str, Any]
    type: str = "image"


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclass
class ToolResultBlock:
    tool_use_id: str
    content: str | list[Any]
    type: str = "tool_result"
    is_error: bool = False


# ── Messages ──


@dataclass
class Message:
    """Base message type."""
    role: str = ""
    content: str | list[Any] = ""


@dataclass
class UserMessage(Message):
    role: str = "user"
    origin: str | None = None


@dataclass
class AssistantMessage(Message):
    role: str = "assistant"


__all__ = [
    "TextBlock",
    "ImageBlock",
    "ToolUseBlock",
    "ToolResultBlock",
    "Message",
    "UserMessage",
    "AssistantMessage",
]