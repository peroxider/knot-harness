"""Computer use automation tool — cordis plugin.

Optional dependency: ``pyautogui``.

Registered as ``ctx.tool_computer_use``.
"""

from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)


class ToolComputerUseComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import pyautogui  # noqa: F401
        except ImportError:
            logger.warning("tool-computer-use disabled: pyautogui not installed")
            dispose = ctx.parent.register("tool_computer_use", {"available": False, "missing_deps": ["pyautogui"]})
            return dispose
        dispose = ctx.parent.register("tool_computer_use", {
            "available": True,
            "screenshot": lambda: "screenshot",
            "click": lambda x, y: f"click at ({x}, {y})",
            "type_text": lambda text: f"type: {text}",
            "move": lambda x, y: f"move to ({x}, {y})",
        })
        return dispose


component = ToolComputerUseComponent()
