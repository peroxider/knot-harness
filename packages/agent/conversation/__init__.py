"""Agent conversation: ordered message list with history cap and serialization.

Maintains the conversation transcript as a list of message dicts. Provides
convenience methods for adding user, assistant, and tool-result messages.
Enforces a configurable max_history cap to bound memory usage.

Registered as ``ctx.conversation`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Conversation:
    """Ordered message list with history cap and serialization.

    This is a simplified cordis port of the clawcodex ``Conversation``
    (clawcodex_ext/agent/conversation.py). The original depends on a
    complex ContentBlock / Message type hierarchy; this version uses plain
    dicts and is self-contained.

    Parameters:
        max_history: Maximum number of messages before oldest are dropped.
                     Default 2000 matches the clawcodex upstream.
    """

    messages: list[dict[str, Any]] = field(default_factory=list)
    max_history: int = 2000

    def add_message(
        self,
        role: str,
        content: str | list[dict[str, Any]],
        *,
        usage: dict[str, Any] | None = None,
    ) -> None:
        """Add a message, dropping oldest if at capacity.

        Args:
            role: "user", "assistant", or "tool"
            content: String text or list of content blocks
            usage: Optional token usage dict (for assistant messages)
        """
        if len(self.messages) >= self.max_history:
            self.messages.pop(0)

        msg: dict[str, Any] = {"role": role, "content": content}
        if usage is not None:
            msg["usage"] = usage
        self.messages.append(msg)

    def add_user_message(self, content: str | list[dict[str, Any]]) -> None:
        """Convenience for adding a user message."""
        self.add_message("user", content)

    def add_assistant_message(
        self,
        content: str | list[dict[str, Any]],
        *,
        usage: dict[str, Any] | None = None,
    ) -> None:
        """Convenience for adding an assistant message."""
        self.add_message("assistant", content, usage=usage)

    def add_tool_result_message(
        self,
        tool_use_id: str,
        content: str | list[dict[str, Any]],
        is_error: bool = False,
        duration_ms: int | None = None,
    ) -> None:
        """Add a tool result as a user-role message with a tool_result block."""
        block: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": content,
            "is_error": is_error,
        }
        if duration_ms is not None:
            block["duration_ms"] = duration_ms
        self.add_message("user", [block])

    def get_messages(self) -> list[dict[str, Any]]:
        """Return a copy of the message list (safe for API consumption)."""
        return list(self.messages)

    def clear(self) -> None:
        """Drop all messages."""
        self.messages.clear()

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a plain dict for persistence."""
        return {
            "messages": list(self.messages),
            "max_history": self.max_history,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Conversation":
        """Deserialize from a plain dict."""
        conv = cls(max_history=data.get("max_history", 2000))
        for msg_data in data.get("messages") or []:
            if isinstance(msg_data, dict):
                conv.messages.append(msg_data)
        return conv


class ConversationComponent:
    """Agent-plane conversation service.

    Creates a per-session Conversation and registers it on the agent
    context. Other agent-plane components (persona, compaction, agent-loop)
    can access it via ``ctx.conversation``.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._conversation: Conversation | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        max_history = cfg.get("maxHistory", 2000)
        self._conversation = Conversation(max_history=max_history)
        dispose = ctx.parent.register("conversation", self._conversation)
        return dispose


component = ConversationComponent()