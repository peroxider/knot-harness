"""Session management — formerly python_cordis.session."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class SessionEvent:
    """A single event emitted during an agent session."""
    type: str
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: float = field(default_factory=time.time)


@dataclass
class Session:
    """Agent session with conversation state and event stream."""

    id: str = ""
    messages: list[dict] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    _events: list[SessionEvent] = field(default_factory=list, repr=False)
    _subscribers: list[Callable] = field(default_factory=list, repr=False)

    def subscribe(self, callback: Callable[[SessionEvent], None]) -> Callable[[], None]:
        """Subscribe to session events. Returns an unsubscribe callable."""
        self._subscribers.append(callback)

        def unsubscribe() -> None:
            try:
                self._subscribers.remove(callback)
            except ValueError:
                pass

        return unsubscribe

    def events(self) -> list[SessionEvent]:
        """Return all recorded session events."""
        return list(self._events)

    def append(self, event_type: str, data: dict[str, Any] | None = None, **kwargs: Any) -> SessionEvent:
        """Emit a session event, notifying all subscribers."""
        merged = dict(data or {})
        merged.update(kwargs)
        event = SessionEvent(type=event_type, data=merged)
        self._events.append(event)
        for sub in self._subscribers:
            try:
                sub(event)
            except Exception:
                pass
        return event

    def clear_events(self) -> None:
        """Clear all recorded events."""
        self._events.clear()

    def derive_messages(self) -> list[dict[str, Any]]:
        """Convert session events back to message dicts for the LLM."""
        result: list[dict[str, Any]] = []
        for event in self._events:
            if event.type == "user/message":
                result.append({"role": "user", "content": event.data.get("content", "")})
            elif event.type == "assistant/message":
                data = event.data
                content: Any = data.get("content", "")
                tool_calls = data.get("tool_calls", [])
                if tool_calls:
                    blocks: list[dict[str, Any]] = []
                    if content:
                        blocks.append({"type": "text", "text": str(content)})
                    for tc in tool_calls:
                        blocks.append({
                            "type": "tool_use",
                            "id": tc.get("id", ""),
                            "name": tc.get("tool", tc.get("name", "")),
                            "input": tc.get("args", tc.get("input", {})),
                        })
                    result.append({"role": "assistant", "content": blocks})
                else:
                    result.append({"role": "assistant", "content": str(content)})
            elif event.type == "tool/result":
                result.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": event.data.get("id", ""),
                        "content": event.data.get("result", event.data.get("output", "")),
                    }],
                })
        return result


class SessionStore:
    """Registry for active sessions."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._subscribers: list[Callable] = []

    def subscribe(self, callback: Callable[[str, Session | None], None]) -> None:
        """Subscribe to session creation events."""
        self._subscribers.append(callback)

    def create(self, session_id: str | None = None, **kwargs: Any) -> Session:
        import uuid

        sid = session_id or str(uuid.uuid4())
        session = Session(id=sid, **kwargs)
        self._sessions[sid] = session
        for sub in self._subscribers:
            sub(sid, session)
        return session

    def get(self, session_id: str) -> Session | None:
        return self._sessions.get(session_id)

    def list(self) -> list[str]:
        return list(self._sessions.keys())