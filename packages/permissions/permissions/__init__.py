"""Agent permissions: middleware for tool execution authorization.

Plugs into the tools_pre_execute waterfall to enforce permission modes
(default, acceptEdits, bypassPermissions, plan).
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from python_cordis.core.hook import hookimpl
from knot_harness.packages.tools.tools.pipeline import REJECT


class PermissionMode(Enum):
    DEFAULT = "default"
    ACCEPT_EDITS = "acceptEdits"
    BYPASS = "bypassPermissions"
    PLAN = "plan"


DESTRUCTIVE_TOOLS = frozenset({
    "bash", "write_file", "edit_file", "web_fetch", "web_search",
    "subagent", "subagent_fork", "workflow",
})


class PermissionsComponent:
    """Permission middleware for tool execution gating.

    inject = ["hooks", "approval", "parent"]
    """

    inject = ["hooks", "approval", "parent"]

    def __init__(self) -> None:
        self._mode = PermissionMode.DEFAULT

    def set_mode(self, mode: PermissionMode) -> None:
        self._mode = mode

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        mode_str = cfg.get("mode", "default")
        self._mode = PermissionMode(mode_str)

        @hookimpl
        def tools_pre_execute(tool: str, request: dict[str, Any], next: Any) -> Any:
            if self._mode == PermissionMode.BYPASS:
                return next()
            if self._mode == PermissionMode.PLAN and tool in DESTRUCTIVE_TOOLS:
                return REJECT
            return next()

        dispose_hook = ctx.on(ctx.hooks, "tools_pre_execute", tools_pre_execute)
        dispose_register = ctx.parent.register("permissions", self)
        ctx.effect(dispose_register)

        def dispose() -> None:
            dispose_hook()
            dispose_register()

        return dispose


component = PermissionsComponent()