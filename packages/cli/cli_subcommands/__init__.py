"""CLI subcommands extension — cordis plugin."""
from __future__ import annotations
from typing import Any
class CliSubcommandsComponent:
    inject: list[str] = ["parent"]
    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("cli_subcommands", {
            "available": True,
            "subcommands": [],
            "register": lambda name, handler: None,
        })
        return dispose
component = CliSubcommandsComponent()
