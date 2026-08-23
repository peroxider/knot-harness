"""bridge_service infrastructure service — cordis plugin."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
class InfraComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", False):
            dispose = ctx.parent.register("bridge_service", {"available": False, "reason": "not enabled"})
            return dispose
        dispose = ctx.parent.register("bridge_service", {"available": True, "config": cfg})
        return dispose
component = InfraComponent()
