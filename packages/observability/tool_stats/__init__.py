"""Tool Stats: cross-session tool and skill invocation statistics.

Records tool and skill calls to a JSONL file with duration, success/failure
status, and optional metadata. Supports buffered writes, thread-safe
concurrent recording, and query/aggregation for analytics.

Registered as ``ctx.tool_stats`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import atexit
import json
import logging
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ToolStatsRecord:
    """A single tool or skill invocation record.

    Parameters:
        agent_id: The agent that made the call.
        kind: "tool" or "skill".
        name: Tool or skill name.
        dur_ms: Execution duration in milliseconds.
        ok: Whether the call succeeded.
        ts: Unix timestamp of the call.
        error: Error message if the call failed.
        params: Optional call parameters (skill only).
        skill_version: Optional skill version (skill only).
    """

    agent_id: str = "main"
    kind: str = "tool"
    name: str = ""
    dur_ms: float = 0.0
    ok: bool = True
    ts: float = field(default_factory=time.time)
    error: str | None = None
    params: dict[str, Any] | None = None
    skill_version: str | None = None


@dataclass
class ToolStatsSummary:
    """Aggregate summary of tool/skill statistics.

    Parameters:
        total_calls: Total number of recorded calls.
        by_name: Per-name call counts.
        by_name_ok: Per-name successful call counts.
        avg_duration_ms: Average call duration.
        error_rate: Fraction of calls that failed (0.0-1.0).
    """

    total_calls: int = 0
    by_name: dict[str, int] = field(default_factory=dict)
    by_name_ok: dict[str, int] = field(default_factory=dict)
    avg_duration_ms: float = 0.0
    error_rate: float = 0.0


class ToolStatsCollector:
    """Records tool and skill invocations to a buffered JSONL file.

    Thread-safe: writes are protected by a lock and buffered for
    efficiency. Records are flushed to disk every 20 entries or 5
    seconds, plus on process exit via atexit.
    """

    def __init__(self, stats_path: str | Path | None = None) -> None:
        self._stats_path = Path(stats_path) if stats_path else Path.home() / ".knot-harness" / "tool_stats.jsonl"
        self._lock = threading.Lock()
        self._buffer: list[str] = []
        self._buffer_flush_size = 20
        self._last_flush: float = time.monotonic()
        atexit.register(self.flush)

    def configure(self, path: str | Path) -> None:
        """Change the output path. Creates parent directories."""
        self._stats_path = Path(path)
        self._stats_path.parent.mkdir(parents=True, exist_ok=True)

    def record_tool(
        self,
        tool_name: str,
        dur_ms: float,
        ok: bool,
        *,
        error: str | None = None,
        agent_id: str = "main",
    ) -> None:
        """Record a tool invocation."""
        self._record(agent_id=agent_id, kind="tool", name=tool_name, dur_ms=dur_ms, ok=ok, error=error)

    def record_skill(
        self,
        skill_name: str,
        dur_ms: float,
        ok: bool,
        *,
        error: str | None = None,
        params: dict[str, Any] | None = None,
        skill_version: str | None = None,
        agent_id: str = "main",
    ) -> None:
        """Record a skill invocation."""
        self._record(
            agent_id=agent_id,
            kind="skill",
            name=skill_name,
            dur_ms=dur_ms,
            ok=ok,
            error=error,
            extra={"params": params, "skill_version": skill_version},
        )

    def _record(
        self,
        agent_id: str,
        kind: str,
        name: str,
        dur_ms: float,
        ok: bool,
        error: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "agent_id": agent_id,
            "kind": kind,
            "ts": time.time(),
            "dur_ms": round(dur_ms, 1),
            "ok": ok,
        }
        if kind == "tool":
            entry["tool"] = name
        else:
            entry["skill"] = name

        if error is not None:
            entry["error"] = error
        if extra:
            entry.update({k: v for k, v in extra.items() if v is not None})

        line = json.dumps(entry, ensure_ascii=False, default=str)
        with self._lock:
            self._buffer.append(line)
            now = time.monotonic()
            if len(self._buffer) >= self._buffer_flush_size or (now - self._last_flush) >= 5.0:
                self._do_flush()
                self._last_flush = now

    def flush(self) -> None:
        """Force-flush the buffer to disk."""
        with self._lock:
            self._do_flush()

    def _do_flush(self) -> None:
        if not self._buffer:
            return
        try:
            self._stats_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self._stats_path, "a", encoding="utf-8") as f:
                f.write("\n".join(self._buffer) + "\n")
            self._buffer.clear()
        except OSError as e:
            logger.warning("tool_stats write failed: %s", e)

    def get_stats(
        self,
        kind: str | None = None,
        agent_id: str | None = None,
        limit: int = 0,
    ) -> list[dict[str, Any]]:
        """Read and return recorded stats, newest first.

        Parameters:
            kind: Filter by "tool" or "skill". None = all.
            agent_id: Filter by agent. None = all.
            limit: Max records to return. 0 = unlimited.
        """
        self.flush()
        path = self._stats_path
        if not path.exists():
            return []

        rows: list[dict[str, Any]] = []
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if kind is not None and row.get("kind") != kind:
                        continue
                    if agent_id is not None and row.get("agent_id") != agent_id:
                        continue
                    rows.append(row)
        except OSError as e:
            logger.warning("tool_stats read failed: %s", e)
            return []

        rows.sort(key=lambda r: r.get("ts", 0.0), reverse=True)
        if limit > 0:
            rows = rows[:limit]
        return rows

    def get_summary(
        self,
        kind: str | None = None,
        agent_id: str | None = None,
    ) -> ToolStatsSummary:
        """Return an aggregate summary of recorded stats."""
        rows = self.get_stats(kind=kind, agent_id=agent_id)
        if not rows:
            return ToolStatsSummary()

        total = len(rows)
        by_name: dict[str, int] = {}
        by_name_ok: dict[str, int] = {}
        total_dur = 0.0
        error_count = 0

        for row in rows:
            name = row.get("tool") or row.get("skill") or "unknown"
            by_name[name] = by_name.get(name, 0) + 1
            if row.get("ok"):
                by_name_ok[name] = by_name_ok.get(name, 0) + 1
            else:
                error_count += 1
            total_dur += row.get("dur_ms", 0.0)

        return ToolStatsSummary(
            total_calls=total,
            by_name=dict(sorted(by_name.items(), key=lambda x: -x[1])),
            by_name_ok=dict(sorted(by_name_ok.items(), key=lambda x: -x[1])),
            avg_duration_ms=round(total_dur / total, 1) if total else 0.0,
            error_rate=round(error_count / total, 3) if total else 0.0,
        )

    def clear_stats(self) -> None:
        """Delete the stats file."""
        try:
            if self._stats_path.exists():
                self._stats_path.unlink()
        except OSError as e:
            logger.warning("tool_stats clear failed: %s", e)


class ToolStatsComponent:
    """Agent-plane tool/skill statistics service.

    Records tool and skill invocations to a JSONL file with duration,
    success/failure status, and optional metadata. Supports buffered
    writes, thread-safe recording, and query/aggregation.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._collector: ToolStatsCollector | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        stats_path = cfg.get("stats_path", None)
        self._collector = ToolStatsCollector(stats_path=stats_path)

        service = {
            "record_tool": self._collector.record_tool,
            "record_skill": self._collector.record_skill,
            "get_stats": self._collector.get_stats,
            "get_summary": self._collector.get_summary,
            "flush": self._collector.flush,
            "configure": self._collector.configure,
            "clear_stats": self._collector.clear_stats,
            "ToolStatsRecord": ToolStatsRecord,
            "ToolStatsSummary": ToolStatsSummary,
        }
        dispose = ctx.parent.register("tool_stats", service)
        return dispose


component = ToolStatsComponent()