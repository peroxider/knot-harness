"""Agent inbox — formerly knot_harness.agent.inbox."""
from __future__ import annotations

NEXT_STEP = "__NEXT_STEP__"


class Inbox:
    """Message inbox for agent communication."""
    def __init__(self) -> None:
        self._messages: list[dict] = []

    def put(self, message: dict) -> None:
        self._messages.append(message)

    def get(self) -> dict | None:
        if self._messages:
            return self._messages.pop(0)
        return None
