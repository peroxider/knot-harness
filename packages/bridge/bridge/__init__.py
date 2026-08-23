"""Multi-session bridge — cordis plugin. Optional deps: httpx."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
class BridgeComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import httpx  # noqa: F401
        except ImportError:
            logger.warning("bridge disabled: httpx not installed")
            dispose = ctx.parent.register("bridge", {"available": False, "missing_deps": ["httpx"]})
            return dispose
        cfg = config or {}
        dispose = ctx.parent.register("bridge", {
            "available": True,
            "sessions": cfg.get("sessions", []),
            "connect": lambda session_id: f"connect to {session_id}",
        })
        return dispose
component = BridgeComponent()
