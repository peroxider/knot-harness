"""Pipeline tool registry — formerly python_cordis.seams.pipeline."""
from __future__ import annotations

from typing import Any

# Rejection sentinel
REJECT = "__REJECT__"


class ToolRegistry:
    """Registry for tool implementations."""

    def __init__(self, hooks: Any = None) -> None:
        self._hooks = hooks
        self._tools: dict[str, Any] = {}

    def register(self, name: str, tool: Any) -> None:
        self._tools[name] = tool

    def get(self, name: str) -> Any:
        return self._tools.get(name)

    def list(self) -> list[str]:
        return list(self._tools.keys())

    def __contains__(self, name: str) -> bool:
        return name in self._tools
