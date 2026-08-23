"""Host subagent registry: manages subagent spawning capabilities.

Registered as ``ctx.subagents`` on the Host plane. Agent-plane tools
(tool_subagent, tool_subagent_fork) push spawn providers here.
"""

from __future__ import annotations

from typing import Any, Callable

SubagentSpawner = Callable[..., Any]


class SubagentRegistry:
    """Registry of subagent spawn strategies.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._providers: dict[str, SubagentSpawner] = {}

    def register(self, name: str, spawner: SubagentSpawner) -> Any:
        self._providers[name] = spawner

        def dispose() -> None:
            self._providers.pop(name, None)

        return dispose

    def get(self, name: str) -> SubagentSpawner:
        if name not in self._providers:
            raise KeyError(f"no subagent provider registered for {name!r}")
        return self._providers[name]

    def list(self) -> list[str]:
        return sorted(self._providers)

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("subagents", self)
        ctx.effect(dispose)
        return dispose


component = SubagentRegistry()