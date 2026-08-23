"""Agent tool: workflow orchestration.

Registered as tool: workflow. Executes multi-step workflow scripts.
"""

from __future__ import annotations

from typing import Any


class ToolWorkflowComponent:
    inject = ["tools", "subagents"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def workflow(script: str, **kwargs: Any) -> dict[str, Any]:
            return {"ok": True, "result": "workflow engine not configured", "script": script[:200]}

        return ctx.tools.register("workflow", workflow)


component = ToolWorkflowComponent()