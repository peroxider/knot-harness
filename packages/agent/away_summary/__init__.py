"""Away summary: agent idle-time context summarization for session resumption.

Generates structured summaries when the agent is idle or a session is
paused, capturing the conversation state, pending tasks, open questions,
and key context needed to resume work efficiently.

Registered as ``ctx.away_summary`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class AwaySummary:
    """A structured summary of agent state when idle or paused.

    Parameters:
        timestamp: When the summary was generated (ISO UTC).
        away_duration_seconds: How long the agent was/will be idle.
        last_activity: What the agent was doing before going idle.
        conversation_summary: Condensed summary of recent conversation.
        pending_tasks: Tasks that were in progress or planned.
        open_questions: Questions that need resolution.
        context_state: Snapshot of relevant context state.
        key_files: Files that were being worked on.
        user_intent: The inferred user goal or intent.
        next_steps: Suggested next actions upon resumption.
    """

    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    away_duration_seconds: float = 0.0
    last_activity: str = ""
    conversation_summary: str = ""
    pending_tasks: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    context_state: dict[str, Any] = field(default_factory=dict)
    key_files: list[str] = field(default_factory=list)
    user_intent: str = ""
    next_steps: list[str] = field(default_factory=list)

    def to_prompt(self) -> str:
        """Format the summary as a prompt for the resuming agent.

        Produce a structured text block that can be injected into the
        system prompt to help the agent resume context efficiently.
        """
        lines = ["## Session Resumption Context", ""]

        if self.user_intent:
            lines.append(f"**User Intent:** {self.user_intent}")
            lines.append("")

        if self.last_activity:
            lines.append(f"**Last Activity:** {self.last_activity}")
            lines.append("")

        if self.conversation_summary:
            lines.append("### Conversation Summary")
            lines.append(self.conversation_summary)
            lines.append("")

        if self.pending_tasks:
            lines.append("### Pending Tasks")
            for task in self.pending_tasks:
                lines.append(f"- [ ] {task}")
            lines.append("")

        if self.open_questions:
            lines.append("### Open Questions")
            for q in self.open_questions:
                lines.append(f"- {q}")
            lines.append("")

        if self.key_files:
            lines.append("### Key Files")
            for f in self.key_files:
                lines.append(f"- `{f}`")
            lines.append("")

        if self.next_steps:
            lines.append("### Suggested Next Steps")
            for step in self.next_steps:
                lines.append(f"- {step}")
            lines.append("")

        away_mins = self.away_duration_seconds / 60
        lines.append(f"*Away for {away_mins:.1f} minutes. Summary generated at {self.timestamp}.*")

        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict."""
        return {
            "timestamp": self.timestamp,
            "away_duration_seconds": self.away_duration_seconds,
            "last_activity": self.last_activity,
            "conversation_summary": self.conversation_summary,
            "pending_tasks": self.pending_tasks,
            "open_questions": self.open_questions,
            "context_state": self.context_state,
            "key_files": self.key_files,
            "user_intent": self.user_intent,
            "next_steps": self.next_steps,
        }


class AwaySummaryManager:
    """Manages away summaries for session resumption.

    Stores summaries in memory and provides structured context for the
    agent to resume work after idle periods. Can be integrated with
    the session lifecycle to auto-generate summaries on pause.
    """

    def __init__(self, max_history: int = 20) -> None:
        self._summaries: list[AwaySummary] = []
        self._max_history = max_history

    def generate_summary(
        self,
        last_activity: str = "",
        conversation_summary: str = "",
        pending_tasks: list[str] | None = None,
        open_questions: list[str] | None = None,
        context_state: dict[str, Any] | None = None,
        key_files: list[str] | None = None,
        user_intent: str = "",
        next_steps: list[str] | None = None,
        away_duration_seconds: float = 0.0,
    ) -> AwaySummary:
        """Generate and store a new away summary.

        Returns the created summary.
        """
        summary = AwaySummary(
            away_duration_seconds=away_duration_seconds,
            last_activity=last_activity,
            conversation_summary=conversation_summary,
            pending_tasks=pending_tasks or [],
            open_questions=open_questions or [],
            context_state=context_state or {},
            key_files=key_files or [],
            user_intent=user_intent,
            next_steps=next_steps or [],
        )
        self._summaries.append(summary)

        # Trim to max history
        while len(self._summaries) > self._max_history:
            self._summaries.pop(0)

        logger.info("Away summary generated (%d tasks, %d questions)",
                     len(summary.pending_tasks), len(summary.open_questions))
        return summary

    def get_last_summary(self) -> AwaySummary | None:
        """Get the most recent away summary, or None."""
        return self._summaries[-1] if self._summaries else None

    def get_summary_history(self, limit: int | None = None) -> list[AwaySummary]:
        """Get historical summaries, most recent last."""
        if limit and limit > 0:
            return self._summaries[-limit:]
        return list(self._summaries)

    def get_resumption_prompt(self) -> str | None:
        """Get the last summary formatted as a resumption prompt."""
        last = self.get_last_summary()
        return last.to_prompt() if last else None

    def clear_summaries(self) -> None:
        """Clear all stored summaries."""
        self._summaries.clear()

    @property
    def summary_count(self) -> int:
        return len(self._summaries)


class AwaySummaryComponent:
    """Agent-plane away summary service.

    Generates and stores structured context summaries for session
    resumption after idle periods. Provides formatted resumption
    prompts for injection into the system prompt.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._manager: AwaySummaryManager | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        max_history = cfg.get("max_history", 20)
        self._manager = AwaySummaryManager(max_history=max_history)

        service = {
            "generate_summary": self._manager.generate_summary,
            "get_last_summary": self._manager.get_last_summary,
            "get_summary_history": self._manager.get_summary_history,
            "get_resumption_prompt": self._manager.get_resumption_prompt,
            "clear_summaries": self._manager.clear_summaries,
            "summary_count": self._manager.summary_count,
            "AwaySummary": AwaySummary,
        }
        dispose = ctx.parent.register("away_summary", service)
        return dispose


component = AwaySummaryComponent()