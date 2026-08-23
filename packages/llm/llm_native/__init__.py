"""Native LLM provider registry — cordis plugin.

Optional dependencies: ``openai``, ``google-genai``, grok SDK.

Registered as ``ctx.llm_native``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class NativeProviderComponent:
    """Agent-plane component for native/SDK LLM providers.

    Checks for available SDKs at apply() time and registers adapters
    for each available provider.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        available = {}
        missing = []

        # Check OpenAI SDK
        try:
            import openai  # noqa: F401
            available["openai"] = True
        except ImportError:
            available["openai"] = False
            missing.append("openai")

        # Check Google GenAI SDK
        try:
            import google.genai  # noqa: F401
            available["gemini"] = True
        except ImportError:
            available["gemini"] = False
            missing.append("google-genai")

        # Check Grok SDK
        try:
            import grok  # noqa: F401
            available["grok"] = True
        except ImportError:
            available["grok"] = False
            missing.append("grok")

        if not any(available.values()):
            logger.warning(
                "llm-native: no native SDKs available. "
                "Install at least one: pip install openai google-genai"
            )

        dispose = ctx.parent.register("llm_native", {
            "available": available,
            "missing_deps": missing,
            "has_openai": available.get("openai", False),
            "has_gemini": available.get("gemini", False),
            "has_grok": available.get("grok", False),
        })
        return dispose


component = NativeProviderComponent()
