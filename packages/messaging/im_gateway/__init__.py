"""IM Gateway — cordis plugin. Optional deps: Slack/Discord/LINE SDKs."""
from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)
class ImGatewayComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        channels = {}
        for ch in cfg.get("channels", ["slack", "discord", "line"]):
            channels[ch] = {"enabled": False, "reason": "SDK not configured"}
        dispose = ctx.parent.register("im_gateway", {"available": True, "channels": channels})
        return dispose
component = ImGatewayComponent()
