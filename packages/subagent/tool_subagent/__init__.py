"""Agent tool: subagent spawning.

Registered as tool: subagent. Uses the subagent registry to spawn
isolated child agents for delegated tasks.
"""

from __future__ import annotations

from typing import Any


class ToolSubagentComponent:
    inject = ["tools", "subagents", "agent_loop"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        provider_name = cfg.get("provider", "spawn")

        def subagent(prompt: str, agent_config: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, Any]:
            try:
                spawner = ctx.subagents.get(provider_name)
                result = spawner(prompt, agent_config or {})
                return {"ok": True, "result": result}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

        return ctx.tools.register("subagent", subagent)


component = ToolSubagentComponent()