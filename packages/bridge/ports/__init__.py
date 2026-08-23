"""Bridge ports — cordis plugin."""
from __future__ import annotations
from typing import Any
class PortsComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("ports", {
            "available": True,
            "transports": ["stdio", "http", "websocket"],
        })
        return dispose
component = PortsComponent()
