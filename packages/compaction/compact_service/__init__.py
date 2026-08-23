"""Compact service — background compaction worker and auto-compact trigger.

Monitors conversation token usage and triggers automatic compaction when
thresholds are exceeded. Provides a service boundary for the /compact
command and background compaction scheduling.

Registered as ``ctx.compact_service`` on the Agent plane.

inject = ["context_collapse", "parent"]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class CompactResult:
    """Result of a compaction operation."""

    action: str  # "compacted", "skipped", "error"
    tokens_before: int
    tokens_after: int
    messages_summarized: int
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    error: str | None = None


@dataclass
class CompactStats:
    """Aggregate compaction statistics."""

    total_compactions: int = 0
    total_messages_summarized: int = 0
    total_tokens_saved: int = 0
    last_compact: CompactResult | None = None
    auto_compactions: int = 0
    manual_compactions: int = 0


# ── Thresholds ──

DEFAULT_AUTO_COMPACT_THRESHOLD = 0.75  # Trigger auto-compact at 75% usage
DEFAULT_TARGET_USAGE = 0.50  # Target 50% usage after compaction
DEFAULT_MIN_MESSAGES_FOR_COMPACT = 10  # Don't compact conversations with < 10 messages


def should_compact(
    token_count: int,
    max_tokens: int,
    *,
    message_count: int = 0,
    threshold: float = DEFAULT_AUTO_COMPACT_THRESHOLD,
    min_messages: int = DEFAULT_MIN_MESSAGES_FOR_COMPACT,
) -> bool:
    """Determine whether auto-compaction should be triggered.

    Returns True when:
    - Token usage exceeds the threshold ratio
    - There are enough messages to make compaction worthwhile
    """
    if max_tokens <= 0:
        return False
    if message_count < min_messages:
        return False
    ratio = token_count / max_tokens
    return ratio >= threshold


def estimate_compact_savings(
    token_count: int,
    max_tokens: int,
    *,
    target_usage: float = DEFAULT_TARGET_USAGE,
) -> int:
    """Estimate how many tokens need to be freed to reach target usage."""
    target_tokens = int(max_tokens * target_usage)
    if token_count <= target_tokens:
        return 0
    return token_count - target_tokens


def estimate_messages_to_summarize(
    token_count: int,
    message_count: int,
    *,
    tokens_to_free: int | None = None,
    max_tokens: int | None = None,
    target_usage: float = DEFAULT_TARGET_USAGE,
) -> int:
    """Estimate how many messages should be summarized to free enough tokens.

    Uses a simple heuristic: assume each message averages token_count/message_count
    tokens, and calculate how many need to be removed.
    """
    if tokens_to_free is None and max_tokens is not None:
        tokens_to_free = estimate_compact_savings(token_count, max_tokens, target_usage=target_usage)
    if tokens_to_free is None or tokens_to_free <= 0:
        return 0
    if message_count <= 0:
        return 0

    avg_tokens_per_message = token_count / message_count
    if avg_tokens_per_message <= 0:
        return 0

    return min(message_count, int(tokens_to_free / avg_tokens_per_message) + 1)


class CompactService:
    """Background compaction worker.

    Monitors conversation health and triggers automatic compaction
    when token usage exceeds configured thresholds. Maintains
    compaction statistics and provides the service boundary for
    the /compact command.

    inject = ["context_collapse", "parent"]
    """

    inject = ["context_collapse", "parent"]

    def __init__(self) -> None:
        self._stats = CompactStats()
        self._auto_compact_enabled = True
        self._threshold = DEFAULT_AUTO_COMPACT_THRESHOLD
        self._target_usage = DEFAULT_TARGET_USAGE

    # ── Public API ──

    def check_and_compact(
        self,
        token_count: int,
        max_tokens: int,
        *,
        message_count: int = 0,
        trigger: str = "auto",
    ) -> CompactResult:
        """Check if compaction is needed and return a result with guidance.

        This does NOT perform the actual compaction — it returns a
        ``CompactResult`` that the caller can use to decide whether
        to invoke the compaction pipeline.
        """
        if not self._auto_compact_enabled and trigger == "auto":
            return CompactResult(
                action="skipped",
                tokens_before=token_count,
                tokens_after=token_count,
                messages_summarized=0,
                error="auto-compact is disabled",
            )

        if not should_compact(
            token_count, max_tokens,
            message_count=message_count,
            threshold=self._threshold,
        ):
            return CompactResult(
                action="skipped",
                tokens_before=token_count,
                tokens_after=token_count,
                messages_summarized=0,
            )

        tokens_to_free = estimate_compact_savings(
            token_count, max_tokens, target_usage=self._target_usage
        )
        messages_to_summarize = estimate_messages_to_summarize(
            token_count, message_count,
            tokens_to_free=tokens_to_free,
        )

        result = CompactResult(
            action="compacted",
            tokens_before=token_count,
            tokens_after=token_count - tokens_to_free,
            messages_summarized=messages_to_summarize,
        )

        # Update stats
        self._stats.total_compactions += 1
        self._stats.total_messages_summarized += messages_to_summarize
        self._stats.total_tokens_saved += tokens_to_free
        self._stats.last_compact = result
        if trigger == "auto":
            self._stats.auto_compactions += 1
        else:
            self._stats.manual_compactions += 1

        logger.info(
            "Compact: freed ~%d tokens, summarized %d messages",
            tokens_to_free, messages_to_summarize,
        )

        return result

    def get_stats(self) -> CompactStats:
        """Return aggregate compaction statistics."""
        return self._stats

    def enable_auto_compact(self) -> None:
        """Enable automatic compaction."""
        self._auto_compact_enabled = True

    def disable_auto_compact(self) -> None:
        """Disable automatic compaction."""
        self._auto_compact_enabled = False

    @property
    def auto_compact_enabled(self) -> bool:
        """Whether automatic compaction is enabled."""
        return self._auto_compact_enabled

    def reset_stats(self) -> None:
        """Reset all compaction statistics."""
        self._stats = CompactStats()

    # ── Cordis lifecycle ──

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._threshold = cfg.get("auto_compact_threshold", DEFAULT_AUTO_COMPACT_THRESHOLD)
        self._target_usage = cfg.get("target_usage", DEFAULT_TARGET_USAGE)
        self._auto_compact_enabled = cfg.get("auto_compact", True)

        service = {
            "check_and_compact": self.check_and_compact,
            "should_compact": should_compact,
            "estimate_compact_savings": estimate_compact_savings,
            "estimate_messages_to_summarize": estimate_messages_to_summarize,
            "get_stats": self.get_stats,
            "enable_auto_compact": self.enable_auto_compact,
            "disable_auto_compact": self.disable_auto_compact,
            "reset_stats": self.reset_stats,
            "auto_compact_enabled": self.auto_compact_enabled,
        }
        dispose = ctx.parent.register("compact_service", service)
        return dispose


component = CompactService()