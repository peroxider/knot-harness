"""Voice/audio tool — cordis plugin.

Optional dependency: ``pyaudio`` or ``speech_recognition``.

Registered as ``ctx.tool_voice``.
"""

from __future__ import annotations
import logging
from typing import Any
logger = logging.getLogger(__name__)


class ToolVoiceComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        available_deps = []
        try:
            import speech_recognition  # noqa: F401
            available_deps.append("speech_recognition")
        except ImportError:
            pass
        try:
            import pyaudio  # noqa: F401
            available_deps.append("pyaudio")
        except ImportError:
            pass
        if not available_deps:
            logger.warning("tool-voice disabled: no audio deps installed (speech_recognition, pyaudio)")
            dispose = ctx.parent.register("tool_voice", {"available": False, "missing_deps": ["speech_recognition", "pyaudio"]})
            return dispose
        dispose = ctx.parent.register("tool_voice", {
            "available": True,
            "available_deps": available_deps,
            "listen": lambda: "voice input",
            "speak": lambda text: f"speak: {text}",
        })
        return dispose


component = ToolVoiceComponent()
