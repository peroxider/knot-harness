"""Session history: historical session listing, browsing, and search.

Provides session history management — list past sessions, retrieve
session metadata, search sessions by content or metadata, and manage
session lifecycle. Works with the persistence layer to discover and
index JSONL session files.

Registered as ``ctx.session_history`` on the Agent plane.

inject = ["persistence", "parent"]
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class SessionSummary:
    """Lightweight metadata summary of a past session.

    Parameters:
        id: Unique session identifier.
        created_at: When the session was created (ISO UTC string).
        updated_at: When the session was last updated (ISO UTC string).
        message_count: Total number of messages in the session.
        tool_call_count: Total number of tool calls executed.
        status: Session status (active, completed, error, abandoned).
        working_directory: The working directory when the session started.
        model: The LLM model used.
        provider: The LLM provider used.
        tags: User-defined or auto-generated session tags.
        title: Human-readable session title (first user message or custom).
    """

    id: str
    created_at: str = ""
    updated_at: str = ""
    message_count: int = 0
    tool_call_count: int = 0
    status: str = "unknown"
    working_directory: str = ""
    model: str = ""
    provider: str = ""
    tags: list[str] = field(default_factory=list)
    title: str = ""


def _extract_title(messages: list[dict[str, Any]]) -> str:
    """Extract a session title from the first user message."""
    for msg in messages:
        if msg.get("role") == "user":
            content = msg.get("content", "")
            if isinstance(content, str) and content.strip():
                text = content.strip()
                return text[:80] + ("..." if len(text) > 80 else "")
    return "(empty session)"


def _count_tool_calls(messages: list[dict[str, Any]]) -> int:
    """Count tool calls in a list of messages."""
    count = 0
    for msg in messages:
        if msg.get("role") == "assistant":
            tool_calls = msg.get("tool_calls", [])
            if isinstance(tool_calls, list):
                count += len(tool_calls)
    return count


def _estimate_status(messages: list[dict[str, Any]]) -> str:
    """Estimate session status from message content."""
    if not messages:
        return "empty"
    last = messages[-1]
    if last.get("role") == "assistant":
        content = last.get("content", "")
        if isinstance(content, str):
            if "error" in content.lower() and "api key" in content.lower():
                return "error"
            if "task complete" in content.lower():
                return "completed"
    return "active"


def _parse_session_file(path: Path) -> SessionSummary | None:
    """Parse a JSONL session file and extract metadata."""
    try:
        messages: list[dict[str, Any]] = []
        first_ts = ""
        last_ts = ""
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                    messages.append(msg)
                    ts = msg.get("timestamp", "")
                    if not first_ts:
                        first_ts = ts
                    last_ts = ts
                except json.JSONDecodeError:
                    continue

        if not messages:
            return None

        session_id = path.stem
        return SessionSummary(
            id=session_id,
            created_at=first_ts,
            updated_at=last_ts,
            message_count=len(messages),
            tool_call_count=_count_tool_calls(messages),
            status=_estimate_status(messages),
            title=_extract_title(messages),
        )
    except Exception as exc:
        logger.warning("Failed to parse session file %s: %s", path, exc)
        return None


class SessionHistory:
    """Session history manager for browsing and searching past sessions.

    Discovers session files from the persistence directory, parses metadata,
    and provides search, filter, and lifecycle management.
    """

    def __init__(self, sessions_dir: str | Path | None = None) -> None:
        self._sessions_dir = Path(sessions_dir) if sessions_dir else Path(".knot-sessions")
        self._cache: dict[str, SessionSummary] = {}
        self._cache_loaded = False

    def _ensure_cache(self) -> None:
        """Load the session cache from disk if not already loaded."""
        if self._cache_loaded:
            return
        self.refresh()

    def refresh(self) -> None:
        """Re-scan the sessions directory and rebuild the cache."""
        self._cache.clear()
        if not self._sessions_dir.exists():
            self._cache_loaded = True
            return

        for path in sorted(self._sessions_dir.glob("*.jsonl"), reverse=True):
            summary = _parse_session_file(path)
            if summary:
                self._cache[summary.id] = summary

        self._cache_loaded = True
        logger.debug("Session history: %d sessions loaded", len(self._cache))

    def list_sessions(
        self,
        status: str | None = None,
        sort_by: str = "updated_at",
        desc: bool = True,
        limit: int | None = 50,
    ) -> list[SessionSummary]:
        """List session summaries, optionally filtered and sorted.

        Parameters:
            status: Filter by session status (active, completed, error, empty).
            sort_by: Field to sort by (created_at, updated_at, message_count).
            desc: Sort descending (most recent first).
            limit: Maximum number of results.
        """
        self._ensure_cache()
        sessions = list(self._cache.values())

        if status:
            sessions = [s for s in sessions if s.status == status]

        if sort_by == "created_at":
            sessions.sort(key=lambda s: s.created_at, reverse=desc)
        elif sort_by == "message_count":
            sessions.sort(key=lambda s: s.message_count, reverse=desc)
        else:
            sessions.sort(key=lambda s: s.updated_at, reverse=desc)

        if limit and limit > 0:
            sessions = sessions[:limit]
        return sessions

    def get_session(self, session_id: str) -> SessionSummary | None:
        """Get a session summary by ID."""
        self._ensure_cache()
        return self._cache.get(session_id)

    def get_recent_sessions(self, count: int = 10) -> list[SessionSummary]:
        """Get the most recently updated sessions."""
        return self.list_sessions(limit=count)

    def search_sessions(self, query: str) -> list[SessionSummary]:
        """Search sessions by title or ID (case-insensitive substring match)."""
        self._ensure_cache()
        q = query.lower()
        results = []
        for s in self._cache.values():
            if q in s.title.lower() or q in s.id.lower():
                results.append(s)
            elif any(q in tag.lower() for tag in s.tags):
                results.append(s)
        results.sort(key=lambda s: s.updated_at, reverse=True)
        return results

    def get_session_count(self) -> dict[str, int]:
        """Return session counts by status."""
        self._ensure_cache()
        counts: dict[str, int] = {}
        for s in self._cache.values():
            counts[s.status] = counts.get(s.status, 0) + 1
        counts["total"] = len(self._cache)
        return counts

    def delete_session(self, session_id: str) -> bool:
        """Delete a session file from disk. Returns True if deleted."""
        self._ensure_cache()
        path = self._sessions_dir / f"{session_id}.jsonl"
        if path.exists():
            try:
                path.unlink()
                self._cache.pop(session_id, None)
                logger.info("Deleted session: %s", session_id)
                return True
            except OSError as exc:
                logger.error("Failed to delete session %s: %s", session_id, exc)
                return False
        return False

    @property
    def sessions_dir(self) -> Path:
        return self._sessions_dir


class SessionHistoryComponent:
    """Agent-plane session history service.

    Provides session listing, browsing, search, and lifecycle management.
    Discovers session files from the persistence directory and parses
    metadata summaries for lightweight browsing.

    inject = ["persistence", "parent"]
    """

    inject = ["persistence", "parent"]

    def __init__(self) -> None:
        self._history: SessionHistory | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        # Determine sessions directory from persistence config or default
        sessions_dir = cfg.get("sessions_dir")
        if not sessions_dir:
            try:
                persistence = ctx.persistence
                if hasattr(persistence, "directory"):
                    sessions_dir = persistence.directory
            except Exception:
                sessions_dir = ".knot-sessions"

        self._history = SessionHistory(sessions_dir=sessions_dir)

        service = {
            "list_sessions": self._history.list_sessions,
            "get_session": self._history.get_session,
            "get_recent_sessions": self._history.get_recent_sessions,
            "search_sessions": self._history.search_sessions,
            "get_session_count": self._history.get_session_count,
            "delete_session": self._history.delete_session,
            "refresh": self._history.refresh,
            "sessions_dir": self._history.sessions_dir,
            "SessionSummary": SessionSummary,
        }
        dispose = ctx.parent.register("session_history", service)
        return dispose


component = SessionHistoryComponent()