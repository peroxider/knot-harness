"""Textual Message subclasses for cross-thread communication.

All communication between the agent-loop worker thread and the Textual UI
goes through these messages via ``App.post_message``. Payloads are
primitive-only to ensure safe marshalling across the thread boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from textual.message import Message


@dataclass
class AgentRunStarted(Message):
    """Emitted right before the worker enters the agent loop."""

    prompt: str


@dataclass
class AssistantChunk(Message):
    """Streaming text chunk from the assistant (live rendering)."""

    text: str


@dataclass
class AssistantMessage(Message):
    """A complete assistant response at the end of a single agent turn."""

    text: str


@dataclass
class SystemNotice(Message):
    """A visible, transcript-backed system event."""

    text: str
    style: str = "muted"


@dataclass
class ToolEventMessage(Message):
    """A tool-use or tool-result event from the agent loop.

    Fields mirror the knot-harness tool event shape.
    """

    kind: str  # "tool_use", "tool_result", "tool_error"
    tool_name: str
    tool_input: dict[str, Any] | None = None
    tool_output: Any | None = None
    tool_use_id: str | None = None
    is_error: bool = False
    error: str | None = None


@dataclass
class AgentRunFinished(Message):
    """Emitted when the agent loop returns (success or error)."""

    response_text: str
    num_turns: int
    usage: dict[str, Any] | None = None
    error: str | None = None


@dataclass
class StateChanged(Message):
    """Coalesced notification that AppState was mutated."""

    hints: tuple[str, ...] = field(default_factory=tuple)


@dataclass
class CancelRequested(Message):
    """User pressed ESC asking to cancel the in-flight agent run."""

    pass


@dataclass
class ExitRequested(Message):
    """User requested exit (Ctrl+C on empty prompt)."""

    source: str = "ctrl-c"