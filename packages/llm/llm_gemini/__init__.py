"""Gemini LLM provider — cordis plugin.

Optional dependency: ``google-genai``.

Registered as ``ctx.llm_gemini``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class GeminiProviderComponent:
    """Agent-plane component for Google Gemini LLM provider.

    Checks for ``google-genai`` at apply() time. If unavailable, logs a
    warning and registers a no-op stub.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import google.genai  # noqa: F401
        except ImportError:
            logger.warning(
                "llm-gemini disabled: google-genai not installed. "
                "Install with: pip install google-genai"
            )
            dispose = ctx.parent.register("llm_gemini", {
                "available": False,
                "missing_deps": ["google-genai"],
            })
            return dispose

        # Lazy-load the actual provider when needed
        from knot_harness.packages.llm.llm_gemini._provider import GeminiProvider

        cfg = config or {}
        provider = GeminiProvider(
            api_key=cfg.get("api_key"),
            model=cfg.get("model", "gemini-2.5-flash"),
        )

        dispose = ctx.parent.register("llm_gemini", {
            "available": True,
            "provider": provider,
            "GeminiProvider": GeminiProvider,
        })
        return dispose


component = GeminiProviderComponent()
