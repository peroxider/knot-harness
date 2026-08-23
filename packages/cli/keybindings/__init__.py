"""Keybindings — cordis plugin. TUI-specific."""
from __future__ import annotations
from typing import Any
class KeybindingsComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("keybindings", {
            "available": True,
            "bindings": {},
            "register": lambda key, action: None,
        })
        return dispose
component = KeybindingsComponent()
