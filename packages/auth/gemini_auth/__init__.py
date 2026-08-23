"""Gemini API key authentication — cordis plugin.

Registered as ``ctx.gemini_auth``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any


@dataclass
class GeminiAuth:
    def load_api_key(self) -> str | None:
        for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            key = os.environ.get(var)
            if key:
                return key
        try:
            from knot_harness.packages.configuration.configuration import get_config
            config = get_config()
            key = config.get("providers", {}).get("gemini", {}).get("api_key", "")
            if key:
                return key
        except Exception:
            pass
        return None

    def is_configured(self) -> bool:
        return self.load_api_key() is not None


class GeminiAuthComponent:
    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        auth = GeminiAuth()
        dispose = ctx.parent.register("gemini_auth", {
            "load_api_key": auth.load_api_key,
            "is_configured": auth.is_configured,
        })
        return dispose


component = GeminiAuthComponent()
