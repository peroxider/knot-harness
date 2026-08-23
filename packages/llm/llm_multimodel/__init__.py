"""Multi-model scheduling provider — cordis plugin.

Provides multi-model routing with strategies (parallel, fallback, routing,
voting) and aggregators (passthrough, first_success, majority_vote, rank,
scoring, fusion).

Dependencies: stdlib only (asyncio, threading, dataclasses).

Registered as ``ctx.llm_multimodel``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class MultiModelComponent:
    """Agent-plane component for multi-model scheduling.

    Registers a router factory that can create multi-model strategies
    wrapping existing LLM providers.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        dispose = ctx.parent.register("llm_multimodel", {
            "available": True,
            "strategies": ["parallel", "fallback", "routing", "voting"],
            "aggregators": [
                "passthrough", "first_success", "majority_vote",
                "rank", "scoring", "fusion",
            ],
            "default_strategy": cfg.get("default_strategy", "fallback"),
            "default_aggregator": cfg.get("default_aggregator", "first_success"),
        })
        return dispose


component = MultiModelComponent()
