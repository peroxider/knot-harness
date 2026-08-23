"""Chrome browser automation tool — cordis plugin.

Optional dependency: ``playwright``.

Registered as ``ctx.tool_chrome``.
"""

from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)


class ToolChromeComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import playwright  # noqa: F401
        except ImportError:
            logger.warning("tool-chrome disabled: playwright not installed")
            dispose = ctx.parent.register("tool_chrome", {"available": False, "missing_deps": ["playwright"]})
            return dispose
        dispose = ctx.parent.register("tool_chrome", {
            "available": True,
            "navigate": lambda url: f"navigate to {url}",
            "screenshot": lambda: "screenshot",
            "click": lambda selector: f"click {selector}",
        })
        return dispose


component = ToolChromeComponent()
