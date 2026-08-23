"""Agent plan mode: restricts agent to read-only during planning.

When active, destructive tools are blocked via the tools_pre_execute
waterfall. The plan mode section is injected into the system prompt.
"""

from __future__ import annotations

from typing import Any

from python_cordis.core.hook import hookimpl
from knot_harness.packages.tools.tools.pipeline import REJECT

DESTRUCTIVE_TOOLS = frozenset({
    "bash", "write_file", "edit_file", "web_fetch", "web_search",
    "subagent", "subagent_fork", "workflow",
})


class PlanModeComponent:
    """Plan mode: block destructive tools, inject plan-mode system prompt.

    inject = ["hooks", "parent"]
    """

    inject = ["hooks", "parent"]

    def __init__(self) -> None:
        self._active = False
        self._section = (
            "You are in plan mode. Stay in plan mode until exit_plan_mode succeeds. "
            "Do not make any file changes or run destructive commands."
        )

    @property
    def active(self) -> bool:
        return self._active

    def enter(self) -> None:
        self._active = True

    def exit(self) -> None:
        self._active = False

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._section = cfg.get("section", self._section)
        self._active = cfg.get("active", False)

        @hookimpl
        def tools_pre_execute(tool: str, request: dict[str, Any], next: Any) -> Any:
            if self._active and tool in DESTRUCTIVE_TOOLS:
                return REJECT
            return next()

        dispose_hook = ctx.on(ctx.hooks, "tools_pre_execute", tools_pre_execute)
        dispose_register = ctx.parent.register("plan_mode", self)
        ctx.effect(dispose_register)

        def dispose() -> None:
            dispose_hook()
            dispose_register()

        return dispose


component = PlanModeComponent()