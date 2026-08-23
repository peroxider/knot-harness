"""IDE integration tool — cordis plugin.

Optional dependency: IDE-specific SDK.

Registered as ``ctx.tool_ide``.
"""

from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)


class ToolIdeComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        enabled_ides = cfg.get("ides", ["vscode"])
        dispose = ctx.parent.register("tool_ide", {
            "available": True,
            "supported_ides": enabled_ides,
            "open_file": lambda path, line=1: f"open {path}:{line}",
            "get_selection": lambda: "",
        })
        return dispose


component = ToolIdeComponent()
