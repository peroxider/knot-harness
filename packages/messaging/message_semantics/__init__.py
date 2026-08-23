"""Message semantics — cordis plugin."""
from __future__ import annotations
from typing import Any
class MessageSemanticsComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("message_semantics", {
            "available": True,
            "parse_mention": lambda text: [],
            "extract_commands": lambda text: [],
        })
        return dispose
component = MessageSemanticsComponent()
