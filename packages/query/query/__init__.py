"""Query engine configuration — cordis plugin.

Provides query configuration types, token budget management, and outbox
event types. The full query engine (LLM streaming loop) is a placeholder
until the agent loop is fully implemented.

Registered as ``ctx.query`` on the Agent plane.

Config keys:
    enabled: whether to activate (default True)
    model: default model name
    max_tokens: max tokens per query
    max_turns: max agent turns per query
    token_budget_enabled: enable token budget tracking

inject = ["parent"]
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class QueryComponent:
    """Agent-plane query engine service.

    Provides QueryConfig, token budget, and outbox event types.
    The full streaming engine is a placeholder pending agent loop completion.

    inject = ["parent"]
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", True):
            return lambda: None

        from ._config import (
            QueryConfig, FrozenQueryConfig, build_query_config,
        )
        from ._token_budget import (
            BudgetTracker, ContinueDecision, StopDecision, TokenBudgetDecision,
            check_token_budget, create_budget_tracker, parse_token_budget,
            find_token_budget_positions, get_budget_continuation_message,
            COMPLETION_THRESHOLD, DIMINISHING_THRESHOLD,
        )
        from ._outbox_types import (
            CronPromptEvent, CronMissedEvent, ProactivePromptEvent,
            GenericOutboxEvent, OutboxEvent, outbox_event_from_dict,
        )

        # Build a default query config from plugin config
        default_config = build_query_config(
            model=cfg.get("model"),
            max_tokens=cfg.get("max_tokens"),
            max_turns=cfg.get("max_turns"),
            token_budget_enabled=cfg.get("token_budget_enabled"),
            query_source=cfg.get("query_source", "cordis_agent"),
        )

        dispose = ctx.parent.register("query", {
            "available": True,
            "QueryConfig": QueryConfig,
            "FrozenQueryConfig": FrozenQueryConfig,
            "build_query_config": build_query_config,
            "default_config": default_config,
            # Token budget
            "BudgetTracker": BudgetTracker,
            "ContinueDecision": ContinueDecision,
            "StopDecision": StopDecision,
            "TokenBudgetDecision": TokenBudgetDecision,
            "check_token_budget": check_token_budget,
            "create_budget_tracker": create_budget_tracker,
            "parse_token_budget": parse_token_budget,
            "find_token_budget_positions": find_token_budget_positions,
            "get_budget_continuation_message": get_budget_continuation_message,
            "COMPLETION_THRESHOLD": COMPLETION_THRESHOLD,
            "DIMINISHING_THRESHOLD": DIMINISHING_THRESHOLD,
            # Outbox
            "CronPromptEvent": CronPromptEvent,
            "CronMissedEvent": CronMissedEvent,
            "ProactivePromptEvent": ProactivePromptEvent,
            "GenericOutboxEvent": GenericOutboxEvent,
            "OutboxEvent": OutboxEvent,
            "outbox_event_from_dict": outbox_event_from_dict,
        })
        ctx.effect(dispose)
        logger.info("Query engine registered (model=%s)", default_config.model)
        return dispose


component = QueryComponent()
