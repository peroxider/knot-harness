"""MCP (Model Context Protocol) tool integration — cordis plugin.

Optional dependency: ``mcp``.

Registered as ``ctx.tool_mcp``.
"""

from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)


class ToolMcpComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import mcp  # noqa: F401
        except ImportError:
            logger.warning("tool-mcp disabled: mcp SDK not installed")
            dispose = ctx.parent.register("tool_mcp", {"available": False, "missing_deps": ["mcp"]})
            return dispose
        cfg = config or {}
        dispose = ctx.parent.register("tool_mcp", {
            "available": True,
            "servers": cfg.get("servers", []),
            "connect": lambda server: f"connect to MCP server: {server}",
        })
        return dispose


component = ToolMcpComponent()
