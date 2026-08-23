"""Host approval service: user permission checks for tool execution.

Registered as ``ctx.approval`` on the Host plane. Plugs into the
``tools_pre_execute`` waterfall to gate destructive operations.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Callable

from python_cordis.core.hook import hookimpl


class ApprovalDecision(Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"


class ApprovalService:
    """Gate for user-authorized tool execution.

    inject = ["hooks", "parent"]
    """

    inject = ["hooks", "parent"]

    def __init__(self) -> None:
        self._rules: dict[str, ApprovalDecision] = {}
        self._ask_handler: Callable[..., ApprovalDecision] | None = None

    def set_rule(self, tool: str, decision: ApprovalDecision) -> None:
        self._rules[tool] = decision

    def set_ask_handler(self, handler: Callable[..., ApprovalDecision]) -> None:
        self._ask_handler = handler

    def check(self, tool: str, request: dict[str, Any]) -> ApprovalDecision:
        decision = self._rules.get(tool)
        if decision is not None:
            return decision
        if self._ask_handler is not None:
            return self._ask_handler(tool, request)
        return ApprovalDecision.ALLOW

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        for tool, rule in cfg.get("rules", {}).items():
            self._rules[tool] = ApprovalDecision(rule)

        @hookimpl
        def tools_pre_execute(tool: str, request: dict[str, Any], next: Any) -> Any:
            from knot_harness.packages.tools.tools.pipeline import REJECT

            decision = self.check(tool, request)
            if decision == ApprovalDecision.DENY:
                return REJECT
            return next()

        dispose_register = ctx.parent.register("approval", self)
        ctx.effect(dispose_register)
        dispose_hook = ctx.on(ctx.hooks, "tools_pre_execute", tools_pre_execute)

        def dispose() -> None:
            dispose_hook()
            dispose_register()

        return dispose


component = ApprovalService()