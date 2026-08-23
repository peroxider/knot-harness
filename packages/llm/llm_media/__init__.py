"""Media generation provider registry — cordis plugin.

Optional dependency: ``httpx``.

Registered as ``ctx.llm_media``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class MediaProviderComponent:
    """Agent-plane component for media generation providers (image/video).

    Checks for ``httpx`` at apply() time.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        try:
            import httpx  # noqa: F401
        except ImportError:
            logger.warning(
                "llm-media disabled: httpx not installed. "
                "Install with: pip install httpx"
            )
            dispose = ctx.parent.register("llm_media", {
                "available": False,
                "missing_deps": ["httpx"],
            })
            return dispose

        cfg = config or {}
        dispose = ctx.parent.register("llm_media", {
            "available": True,
            "image_providers": cfg.get("image_providers", []),
            "video_providers": cfg.get("video_providers", []),
        })
        return dispose


component = MediaProviderComponent()
