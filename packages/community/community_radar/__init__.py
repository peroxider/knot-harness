"""Community radar: trend detection and awareness for the agent.

Tracks technology trends, community signals, and ecosystem changes.
Provides the agent with awareness of emerging patterns, popular
libraries, security advisories, and community best practices.

Registered as ``ctx.community_radar`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class TrendCategory(Enum):
    """Category of a community trend or signal."""

    LIBRARY = "library"
    FRAMEWORK = "framework"
    TOOL = "tool"
    LANGUAGE = "language"
    PATTERN = "pattern"
    SECURITY = "security"
    PERFORMANCE = "performance"
    GENERAL = "general"


class TrendSentiment(Enum):
    """Sentiment of a trend."""

    POSITIVE = "positive"
    NEUTRAL = "neutral"
    NEGATIVE = "negative"
    CAUTIONARY = "cautionary"


@dataclass
class Trend:
    """A detected community trend or signal.

    Parameters:
        key: Unique identifier for this trend (e.g. "rust_growth").
        category: The trend category.
        description: Human-readable trend description.
        sentiment: Overall sentiment of the trend.
        source_count: Number of sources reporting this trend.
        first_seen: When the trend was first detected (ISO UTC).
        last_seen: When the trend was last updated (ISO UTC).
        tags: Searchable tags.
        confidence: Detection confidence (0.0-1.0).
        related_technologies: Technologies related to this trend.
        url: Optional reference URL.
    """

    key: str
    category: TrendCategory = TrendCategory.GENERAL
    description: str = ""
    sentiment: TrendSentiment = TrendSentiment.NEUTRAL
    source_count: int = 0
    first_seen: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_seen: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    tags: list[str] = field(default_factory=list)
    confidence: float = 0.5
    related_technologies: list[str] = field(default_factory=list)
    url: str = ""

    def is_actionable(self) -> bool:
        """Whether this trend warrants action from the agent."""
        if self.sentiment == TrendSentiment.CAUTIONARY:
            return True
        if self.category == TrendCategory.SECURITY and self.confidence > 0.5:
            return True
        return self.confidence > 0.7

    def age_days(self) -> float:
        """How many days since this trend was first seen."""
        try:
            first = datetime.fromisoformat(self.first_seen)
            delta = datetime.now(timezone.utc) - first.replace(tzinfo=timezone.utc)
            return delta.total_seconds() / 86400
        except Exception:
            return 0.0


class TrendTracker:
    """Tracks and manages community trends and signals.

    Stores trend observations, updates them with new sources, and
    provides filtering and retrieval by category, sentiment, or
    actionable status.
    """

    def __init__(self) -> None:
        self._trends: dict[str, Trend] = {}

    def track_trend(
        self,
        key: str,
        description: str,
        category: TrendCategory | str = TrendCategory.GENERAL,
        sentiment: TrendSentiment | str = TrendSentiment.NEUTRAL,
        confidence: float = 0.5,
        tags: list[str] | None = None,
        related_technologies: list[str] | None = None,
        url: str = "",
    ) -> Trend:
        """Record or update a trend observation.

        If the trend key already exists, the source count is incremented
        and the last_seen timestamp is updated. Confidence is averaged
        with the new observation.
        """
        if isinstance(category, str):
            category = TrendCategory(category)
        if isinstance(sentiment, str):
            sentiment = TrendSentiment(sentiment)

        if key in self._trends:
            existing = self._trends[key]
            existing.source_count += 1
            existing.last_seen = datetime.now(timezone.utc).isoformat()
            existing.confidence = (existing.confidence + confidence) / 2
            if description:
                existing.description = description
            if tags:
                existing.tags.extend(t for t in tags if t not in existing.tags)
            if related_technologies:
                existing.related_technologies.extend(
                    t for t in related_technologies if t not in existing.related_technologies
                )
            return existing

        trend = Trend(
            key=key,
            category=category,
            description=description,
            sentiment=sentiment,
            source_count=1,
            tags=tags or [],
            confidence=confidence,
            related_technologies=related_technologies or [],
            url=url,
        )
        self._trends[key] = trend
        logger.debug("New trend detected: %s [%s]", key, category.value)
        return trend

    def get_trend(self, key: str) -> Trend | None:
        """Get a specific trend by key."""
        return self._trends.get(key)

    def get_trends(
        self,
        category: TrendCategory | str | None = None,
        sentiment: TrendSentiment | str | None = None,
        min_confidence: float = 0.0,
        actionable_only: bool = False,
        limit: int | None = None,
    ) -> list[Trend]:
        """Get trends, optionally filtered."""
        if isinstance(category, str):
            category = TrendCategory(category)
        if isinstance(sentiment, str):
            sentiment = TrendSentiment(sentiment)

        results = []
        for trend in self._trends.values():
            if category is not None and trend.category != category:
                continue
            if sentiment is not None and trend.sentiment != sentiment:
                continue
            if trend.confidence < min_confidence:
                continue
            if actionable_only and not trend.is_actionable():
                continue
            results.append(trend)

        results.sort(key=lambda t: (t.confidence, t.source_count), reverse=True)
        if limit and limit > 0:
            results = results[:limit]
        return results

    def get_actionable_trends(self) -> list[Trend]:
        """Get trends that warrant action."""
        return self.get_trends(actionable_only=True)

    def get_security_trends(self) -> list[Trend]:
        """Get security-related trends."""
        return self.get_trends(category=TrendCategory.SECURITY)

    def get_trend_summary(self) -> dict[str, Any]:
        """Return a summary of tracked trends."""
        categories: dict[str, int] = {}
        sentiments: dict[str, int] = {}
        for trend in self._trends.values():
            cat = trend.category.value
            categories[cat] = categories.get(cat, 0) + 1
            sent = trend.sentiment.value
            sentiments[sent] = sentiments.get(sent, 0) + 1

        avg_conf = (
            sum(t.confidence for t in self._trends.values()) / len(self._trends)
            if self._trends else 0
        )

        return {
            "total_trends": len(self._trends),
            "actionable_trends": len(self.get_actionable_trends()),
            "by_category": categories,
            "by_sentiment": sentiments,
            "average_confidence": round(avg_conf, 2),
        }

    def list_categories(self) -> list[str]:
        """List trend categories that have at least one trend."""
        cats = set()
        for trend in self._trends.values():
            cats.add(trend.category.value)
        return sorted(cats)

    def clear_trends(self) -> None:
        """Clear all tracked trends."""
        self._trends.clear()

    def remove_trend(self, key: str) -> bool:
        """Remove a specific trend. Returns True if it existed."""
        if key in self._trends:
            del self._trends[key]
            return True
        return False


class CommunityRadarComponent:
    """Agent-plane community trend detection service.

    Tracks technology trends, ecosystem signals, and community patterns
    to provide the agent with awareness of emerging developments.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._tracker: TrendTracker | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._tracker = TrendTracker()

        service = {
            "track_trend": self._tracker.track_trend,
            "get_trend": self._tracker.get_trend,
            "get_trends": self._tracker.get_trends,
            "get_actionable_trends": self._tracker.get_actionable_trends,
            "get_security_trends": self._tracker.get_security_trends,
            "get_trend_summary": self._tracker.get_trend_summary,
            "list_categories": self._tracker.list_categories,
            "clear_trends": self._tracker.clear_trends,
            "remove_trend": self._tracker.remove_trend,
            "Trend": Trend,
            "TrendCategory": TrendCategory,
            "TrendSentiment": TrendSentiment,
        }
        dispose = ctx.parent.register("community_radar", service)
        return dispose


component = CommunityRadarComponent()