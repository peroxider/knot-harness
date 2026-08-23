"""Messaging transport — cordis plugin."""
from __future__ import annotations
from typing import Any
class MessagingTransportComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("messaging_transport", {
            "available": True,
            "send": lambda channel, msg: None,
            "receive": lambda channel: [],
        })
        return dispose
component = MessagingTransportComponent()
