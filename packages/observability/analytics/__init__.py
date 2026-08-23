"""Analytics: event logging with pluggable sinks.

Provides an analytics event system with typed events, session metadata
collection, and pluggable sinks (null, console, file). Events are
emitted to a configurable sink and can be consumed by downstream
observability plugins (e.g., Langfuse, telemetry).

Registered as ``ctx.analytics`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import atexit
import json
import logging
import platform
import sys
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


# ── Event Types ──

class EventType(str, Enum):
    """Standard analytics event types."""

    SESSION_START = "session_start"
    SESSION_END = "session_end"
    TURN_START = "turn_start"
    TURN_END = "turn_end"
    TOOL_USE = "tool_use"
    TOOL_RESULT = "tool_result"
    COMPACT = "compact"
    ERROR = "error"
    PERMISSION_PROMPT = "permission_prompt"
    PERMISSION_DECISION = "permission_decision"
    MODEL_SWITCH = "model_switch"
    AGENT_SPAWN = "agent_spawn"
    AGENT_COMPLETE = "agent_complete"
    IMAGE_PROCESSING = "image_processing"


@dataclass
class AnalyticsEvent:
    """A single analytics event.

    Parameters:
        type: Event category.
        timestamp: Unix timestamp of the event.
        session_id: Owning session identifier.
        model: Active model name when the event fired.
        data: Arbitrary event payload.
    """

    type: EventType
    timestamp: float = field(default_factory=time.time)
    session_id: str = ""
    model: str = ""
    data: dict[str, Any] = field(default_factory=dict)


# ── Sinks ──

class AnalyticsSink(ABC):
    """Base class for analytics event destinations."""

    @abstractmethod
    def emit(self, event: AnalyticsEvent) -> None:
        """Emit an analytics event."""

    def flush(self) -> None:
        """Flush any buffered events."""

    def close(self) -> None:
        """Close the sink and release resources."""


class NullSink(AnalyticsSink):
    """Discards all events. Default sink."""

    def emit(self, event: AnalyticsEvent) -> None:
        pass


class ConsoleSink(AnalyticsSink):
    """Prints events to stderr."""

    def emit(self, event: AnalyticsEvent) -> None:
        print(
            f"[analytics] {event.type.value} session={event.session_id} model={event.model}",
            file=sys.stderr,
        )


class FileSink(AnalyticsSink):
    """Appends events as JSONL to a file with buffered writes."""

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._buffer: list[str] = []
        self._max_buffer = 50

    def emit(self, event: AnalyticsEvent) -> None:
        entry: dict[str, Any] = {
            "type": event.type.value,
            "timestamp": event.timestamp,
            "session_id": event.session_id,
            "model": event.model,
            **event.data,
        }
        self._buffer.append(json.dumps(entry, default=str))
        if len(self._buffer) >= self._max_buffer:
            self.flush()

    def flush(self) -> None:
        if not self._buffer:
            return
        try:
            with self._path.open("a") as f:
                for line in self._buffer:
                    f.write(line + "\n")
            self._buffer.clear()
        except OSError:
            logger.exception("Failed to flush analytics to %s", self._path)

    def close(self) -> None:
        self.flush()


# ── Session Metadata ──

@dataclass
class SessionAnalyticsMetadata:
    """Metadata collected at session start for analytics.

    Parameters:
        session_id: Session identifier.
        model: Active model name.
        os_name: Operating system name.
        os_version: Operating system version.
        python_version: Python interpreter version.
        ide_type: IDE or editor type.
        ide_version: IDE or editor version.
        is_non_interactive: Whether the session is headless.
        is_resume: Whether this is a resumed session.
        start_time: Unix timestamp of session start.
        extra: Arbitrary additional metadata.
    """

    session_id: str = ""
    model: str = ""
    os_name: str = ""
    os_version: str = ""
    python_version: str = ""
    ide_type: str = ""
    ide_version: str = ""
    is_non_interactive: bool = False
    is_resume: bool = False
    start_time: float = field(default_factory=time.time)
    extra: dict[str, Any] = field(default_factory=dict)


def collect_session_metadata(
    session_id: str = "",
    model: str = "",
    ide_type: str = "",
    ide_version: str = "",
    is_non_interactive: bool = False,
    is_resume: bool = False,
    start_time: float | None = None,
    extra: dict[str, object] | None = None,
) -> SessionAnalyticsMetadata:
    """Collect session metadata from the environment."""
    return SessionAnalyticsMetadata(
        session_id=session_id,
        model=model,
        os_name=platform.system(),
        os_version=platform.release(),
        python_version=platform.python_version(),
        ide_type=ide_type,
        ide_version=ide_version,
        is_non_interactive=is_non_interactive,
        is_resume=is_resume,
        start_time=start_time if start_time is not None else time.time(),
        extra=dict(extra) if extra else {},
    )


# ── Analytics Controller ──

class AnalyticsController:
    """Manages analytics event logging with a configurable sink.

    Instance-based (not global) — each session gets its own controller
    via the cordis component. The sink is swappable at runtime.
    """

    def __init__(self) -> None:
        self._sink: AnalyticsSink = NullSink()

    def set_sink(self, sink: AnalyticsSink) -> None:
        """Replace the current analytics sink."""
        self._sink = sink

    def get_sink(self) -> AnalyticsSink:
        """Get the current analytics sink."""
        return self._sink

    def log_event(
        self,
        event_type: EventType,
        session_id: str = "",
        model: str = "",
        **data: Any,
    ) -> AnalyticsEvent:
        """Log an analytics event to the current sink."""
        event = AnalyticsEvent(
            type=event_type,
            session_id=session_id,
            model=model,
            data=data,
        )
        self._sink.emit(event)
        return event

    def flush(self) -> None:
        """Flush the current sink."""
        self._sink.flush()

    def close(self) -> None:
        """Close the current sink."""
        self._sink.close()


# ── Cordis Component ──

class AnalyticsComponent:
    """Agent-plane analytics service.

    Provides typed event logging with pluggable sinks (null, console,
    file) and session metadata collection. Each session gets its own
    controller; the sink is swappable at runtime.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._controller: AnalyticsController | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._controller = AnalyticsController()

        cfg = config or {}
        sink_type = cfg.get("sink", "null")
        sink_path = cfg.get("sink_path", "")

        if sink_type == "console":
            self._controller.set_sink(ConsoleSink())
        elif sink_type == "file" and sink_path:
            self._controller.set_sink(FileSink(sink_path))
        # default: NullSink (already set)

        atexit.register(self._controller.close)

        service = {
            "log_event": self._controller.log_event,
            "set_sink": self._controller.set_sink,
            "get_sink": self._controller.get_sink,
            "flush": self._controller.flush,
            "close": self._controller.close,
            "collect_session_metadata": collect_session_metadata,
            "EventType": EventType,
            "AnalyticsEvent": AnalyticsEvent,
            "AnalyticsSink": AnalyticsSink,
            "NullSink": NullSink,
            "ConsoleSink": ConsoleSink,
            "FileSink": FileSink,
            "SessionAnalyticsMetadata": SessionAnalyticsMetadata,
        }
        dispose = ctx.parent.register("analytics", service)
        return dispose


component = AnalyticsComponent()