"""Frontend web plugin — cordis plugin. Optional deps: web framework."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
class FrontendComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", False):
            dispose = ctx.parent.register("frontend", {"available": False, "reason": "not enabled"})
            return dispose
        dispose = ctx.parent.register("frontend", {"available": True, "port": cfg.get("port", 3000)})
        return dispose
component = FrontendComponent()
