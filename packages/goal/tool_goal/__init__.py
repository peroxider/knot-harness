"""Agent tool: goal management.

Registered as tool: goal.
"""

from __future__ import annotations

from typing import Any


class ToolGoalComponent:
    inject = ["tools"]

    def __init__(self) -> None:
        self._current_goal: str | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def goal(action: str = "get", objective: str = "", **kwargs: Any) -> dict[str, Any]:
            if action == "set":
                self._current_goal = objective
                return {"ok": True, "goal": objective}
            elif action == "get":
                return {"ok": True, "goal": self._current_goal}
            return {"ok": False, "error": f"unknown action {action!r}"}

        return ctx.tools.register("goal", goal)


component = ToolGoalComponent()