"""Session intelligence: analytics and insights from agent sessions.

Extracts patterns, metrics, and insights from session data. Provides
tool usage statistics, conversation flow analysis, productivity metrics,
and trend detection across multiple sessions.

Registered as ``ctx.session_intelligence`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class ToolUsageStats:
    """Statistics for a single tool across sessions.

    Parameters:
        tool_name: The tool identifier.
        total_calls: Total number of invocations.
        successful_calls: Number of successful invocations.
        failed_calls: Number of failed invocations.
        average_duration_ms: Average execution time in milliseconds.
        first_used: When the tool was first used (ISO UTC).
        last_used: When the tool was last used (ISO UTC).
    """

    tool_name: str
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    average_duration_ms: float = 0.0
    first_used: str = ""
    last_used: str = ""

    @property
    def success_rate(self) -> float:
        if self.total_calls == 0:
            return 1.0
        return self.successful_calls / self.total_calls


@dataclass
class SessionMetrics:
    """Aggregate metrics for a single session.

    Parameters:
        session_id: The session identifier.
        message_count: Total messages exchanged.
        user_message_count: Messages from the user.
        assistant_message_count: Messages from the agent.
        tool_call_count: Tool invocations.
        tool_usage: Per-tool usage counts.
        duration_seconds: Session duration.
        tokens_used: Estimated token usage.
        status: Session status.
        created_at: Session start time.
    """

    session_id: str
    message_count: int = 0
    user_message_count: int = 0
    assistant_message_count: int = 0
    tool_call_count: int = 0
    tool_usage: dict[str, int] = field(default_factory=dict)
    duration_seconds: float = 0.0
    tokens_used: int = 0
    status: str = "unknown"
    created_at: str = ""


@dataclass
class SessionInsight:
    """A single insight derived from session analysis.

    Parameters:
        category: The insight category (productivity, quality, patterns, risk).
        description: Human-readable insight description.
        severity: How important this insight is (info, warning, critical).
        metric_name: The metric this insight is based on.
        metric_value: The value that triggered the insight.
        recommendation: Suggested action.
    """

    category: str
    description: str
    severity: str = "info"
    metric_name: str = ""
    metric_value: Any = None
    recommendation: str = ""


class SessionAnalyzer:
    """Analyzes session data to produce metrics and insights.

    Tracks tool usage patterns, message flow, productivity signals,
    and generates actionable insights from session history.
    """

    def __init__(self) -> None:
        self._tool_stats: dict[str, ToolUsageStats] = {}
        self._session_metrics: dict[str, SessionMetrics] = {}
        self._insights: list[SessionInsight] = []

    def record_session(
        self,
        session_id: str,
        message_count: int = 0,
        user_message_count: int = 0,
        assistant_message_count: int = 0,
        tool_call_count: int = 0,
        tool_usage: dict[str, int] | None = None,
        duration_seconds: float = 0.0,
        tokens_used: int = 0,
        status: str = "unknown",
        created_at: str = "",
    ) -> SessionMetrics:
        """Record metrics for a session. Returns the created SessionMetrics."""
        metrics = SessionMetrics(
            session_id=session_id,
            message_count=message_count,
            user_message_count=user_message_count,
            assistant_message_count=assistant_message_count,
            tool_call_count=tool_call_count,
            tool_usage=tool_usage or {},
            duration_seconds=duration_seconds,
            tokens_used=tokens_used,
            status=status,
            created_at=created_at or datetime.now(timezone.utc).isoformat(),
        )
        self._session_metrics[session_id] = metrics

        for tool_name, count in (tool_usage or {}).items():
            if tool_name not in self._tool_stats:
                self._tool_stats[tool_name] = ToolUsageStats(tool_name=tool_name)
            stats = self._tool_stats[tool_name]
            stats.total_calls += count
            stats.successful_calls += count
            stats.last_used = created_at or datetime.now(timezone.utc).isoformat()
            if not stats.first_used:
                stats.first_used = stats.last_used

        return metrics

    def get_tool_usage_stats(self) -> list[ToolUsageStats]:
        """Get tool usage statistics across all recorded sessions."""
        return sorted(
            self._tool_stats.values(),
            key=lambda s: s.total_calls,
            reverse=True,
        )

    def get_most_used_tools(self, top_n: int = 10) -> list[ToolUsageStats]:
        """Get the top N most-used tools."""
        return self.get_tool_usage_stats()[:top_n]

    def get_session_metrics(self, session_id: str) -> SessionMetrics | None:
        """Get metrics for a specific session."""
        return self._session_metrics.get(session_id)

    def get_aggregate_metrics(self) -> dict[str, Any]:
        """Compute aggregate metrics across all sessions."""
        sessions = list(self._session_metrics.values())
        if not sessions:
            return {"session_count": 0}

        total_messages = sum(s.message_count for s in sessions)
        total_tool_calls = sum(s.tool_call_count for s in sessions)
        total_tokens = sum(s.tokens_used for s in sessions)

        return {
            "session_count": len(sessions),
            "total_messages": total_messages,
            "total_tool_calls": total_tool_calls,
            "total_tokens_used": total_tokens,
            "average_messages_per_session": round(total_messages / len(sessions), 1) if sessions else 0,
            "average_tool_calls_per_session": round(total_tool_calls / len(sessions), 1) if sessions else 0,
            "average_tokens_per_session": round(total_tokens / len(sessions)) if sessions else 0,
            "unique_tools_used": len(self._tool_stats),
            "tool_usage": {k: v.total_calls for k, v in self._tool_stats.items()},
        }

    def analyze_conversation_flow(self, session_id: str) -> dict[str, Any]:
        """Analyze the conversation flow pattern for a session."""
        metrics = self._session_metrics.get(session_id)
        if not metrics:
            return {"error": "Session not found"}

        user_ratio = (
            metrics.user_message_count / metrics.message_count
            if metrics.message_count > 0 else 0
        )
        tool_ratio = (
            metrics.tool_call_count / metrics.message_count
            if metrics.message_count > 0 else 0
        )

        pattern = "balanced"
        if tool_ratio > 0.5:
            pattern = "tool_heavy"
        elif user_ratio > 0.5:
            pattern = "conversational"

        return {
            "session_id": session_id,
            "pattern": pattern,
            "user_message_ratio": round(user_ratio, 2),
            "tool_call_ratio": round(tool_ratio, 2),
            "message_count": metrics.message_count,
            "tool_call_count": metrics.tool_call_count,
        }

    def generate_insights(self) -> list[SessionInsight]:
        """Generate insights from session data."""
        insights: list[SessionInsight] = []
        aggregate = self.get_aggregate_metrics()

        if aggregate["session_count"] == 0:
            return insights

        tool_stats = self.get_tool_usage_stats()
        if tool_stats:
            most_used = tool_stats[0]
            if most_used.total_calls > 50:
                insights.append(SessionInsight(
                    category="patterns",
                    description=f"'{most_used.tool_name}' is the most-used tool ({most_used.total_calls} calls)",
                    severity="info",
                    metric_name="tool_usage",
                    metric_value=most_used.total_calls,
                    recommendation="Consider optimizing or caching results for this tool.",
                ))

        if aggregate["session_count"] > 20:
            insights.append(SessionInsight(
                category="productivity",
                description=f"High session count ({aggregate['session_count']}) — consider consolidating",
                severity="info",
                metric_name="session_count",
                metric_value=aggregate["session_count"],
            ))

        if aggregate["total_tokens_used"] > 1_000_000:
            insights.append(SessionInsight(
                category="patterns",
                description=f"High token usage ({aggregate['total_tokens_used']:,})",
                severity="warning",
                metric_name="total_tokens_used",
                metric_value=aggregate["total_tokens_used"],
                recommendation="Review compaction settings and context window.",
            ))

        self._insights = insights
        return insights

    def get_insights(self) -> list[SessionInsight]:
        """Get previously generated insights."""
        return list(self._insights)

    def clear(self) -> None:
        """Clear all recorded data."""
        self._tool_stats.clear()
        self._session_metrics.clear()
        self._insights.clear()


class SessionIntelligenceComponent:
    """Agent-plane session analytics and insights service.

    Records session metrics, tracks tool usage patterns, analyzes
    conversation flow, and generates actionable insights from
    session data.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._analyzer = SessionAnalyzer()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "record_session": self._analyzer.record_session,
            "get_tool_usage_stats": self._analyzer.get_tool_usage_stats,
            "get_most_used_tools": self._analyzer.get_most_used_tools,
            "get_session_metrics": self._analyzer.get_session_metrics,
            "get_aggregate_metrics": self._analyzer.get_aggregate_metrics,
            "analyze_conversation_flow": self._analyzer.analyze_conversation_flow,
            "generate_insights": self._analyzer.generate_insights,
            "get_insights": self._analyzer.get_insights,
            "clear": self._analyzer.clear,
            "SessionMetrics": SessionMetrics,
            "ToolUsageStats": ToolUsageStats,
            "SessionInsight": SessionInsight,
        }
        dispose = ctx.parent.register("session_intelligence", service)
        return dispose


component = SessionIntelligenceComponent()