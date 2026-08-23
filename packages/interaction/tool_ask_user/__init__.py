"""Agent tool: ask user for input or confirmation.

Registered as tool: ask_user.
"""

from __future__ import annotations

from typing import Any


class ToolAskUserComponent:
    inject = ["tools", "approval"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def ask_user(question: str, **kwargs: Any) -> dict[str, Any]:
            return {"question": question, "response": None, "note": "ask_user requires a connected frontend"}

        return ctx.tools.register("ask_user", ask_user)


component = ToolAskUserComponent()