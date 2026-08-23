"""agent_dashboard extension — cordis plugin. Optional deps vary by extension."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
class ExtensionComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", False):
            dispose = ctx.parent.register("agent_dashboard", {"available": False, "reason": "not enabled"})
            return dispose
        dispose = ctx.parent.register("agent_dashboard", {"available": True, "config": cfg})
        return dispose
component = ExtensionComponent()
