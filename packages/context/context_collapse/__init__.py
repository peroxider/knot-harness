"""Context collapse monitor — quality degradation detection for context windows.

Monitors token usage against the model's context window and provides
health status and actionable recommendations. Detects when the context
is approaching capacity and quality may degrade due to truncation or
excessive compaction.

Registered as ``ctx.context_collapse`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from enum import Enum
from typing import Any


class CollapseStatus(Enum):
    """Context health status levels."""

    HEALTHY = "healthy"
    WARNING = "warning"
    CRITICAL = "critical"
    COLLAPSED = "collapsed"


# ── Thresholds (as fractions of context window) ──

DEFAULT_WARNING_THRESHOLD = 0.70   # 70% — start planning compaction
DEFAULT_CRITICAL_THRESHOLD = 0.85  # 85% — compaction urgent
DEFAULT_COLLAPSE_THRESHOLD = 0.95  # 95% — quality likely degraded

# ── Model context window sizes (tokens) ──

MODEL_CONTEXT_WINDOWS: dict[str, int] = {
    "claude-opus-4-7": 200_000,
    "claude-sonnet-4-6": 200_000,
    "claude-haiku-4-5": 200_000,
    "claude-3-5-sonnet": 200_000,
    "claude-3-opus": 200_000,
    "claude-3-haiku": 200_000,
    "gpt-4o": 128_000,
    "gpt-4-turbo": 128_000,
    "deepseek-v4": 1_000_000,
    "deepseek-chat": 128_000,
}

DEFAULT_CONTEXT_WINDOW = 200_000


def get_context_window(model: str | None = None) -> int:
    """Return the context window size for a model, or the default."""
    if model is None:
        return DEFAULT_CONTEXT_WINDOW
    return MODEL_CONTEXT_WINDOWS.get(model, DEFAULT_CONTEXT_WINDOW)


def check_health(
    token_count: int,
    max_tokens: int | None = None,
    *,
    warning_threshold: float = DEFAULT_WARNING_THRESHOLD,
    critical_threshold: float = DEFAULT_CRITICAL_THRESHOLD,
    collapse_threshold: float = DEFAULT_COLLAPSE_THRESHOLD,
) -> CollapseStatus:
    """Check context health based on token usage.

    Returns a ``CollapseStatus`` indicating the severity level.
    """
    if max_tokens is None:
        max_tokens = DEFAULT_CONTEXT_WINDOW

    if max_tokens <= 0:
        return CollapseStatus.HEALTHY

    ratio = token_count / max_tokens

    if ratio >= collapse_threshold:
        return CollapseStatus.COLLAPSED
    elif ratio >= critical_threshold:
        return CollapseStatus.CRITICAL
    elif ratio >= warning_threshold:
        return CollapseStatus.WARNING
    else:
        return CollapseStatus.HEALTHY


def get_usage_ratio(token_count: int, max_tokens: int | None = None) -> float:
    """Return the current context usage ratio (0.0 to 1.0+)."""
    if max_tokens is None:
        max_tokens = DEFAULT_CONTEXT_WINDOW
    if max_tokens <= 0:
        return 0.0
    return token_count / max_tokens


def get_recommendation(
    token_count: int,
    max_tokens: int | None = None,
    *,
    status: CollapseStatus | None = None,
) -> str:
    """Return a human-readable recommendation based on context health.

    The recommendation suggests actions the agent or user can take to
    reduce context pressure.
    """
    if status is None:
        status = check_health(token_count, max_tokens)

    if max_tokens is None:
        max_tokens = DEFAULT_CONTEXT_WINDOW

    ratio = get_usage_ratio(token_count, max_tokens)
    pct = ratio * 100
    remaining = max_tokens - token_count

    if status == CollapseStatus.HEALTHY:
        return (
            f"Context is healthy ({pct:.0f}% used, {remaining:,} tokens remaining). "
            "No action needed."
        )
    elif status == CollapseStatus.WARNING:
        return (
            f"Context is filling up ({pct:.0f}% used, {remaining:,} tokens remaining). "
            "Consider: (1) compacting the conversation with /compact, "
            "(2) starting a new session for unrelated work, "
            "(3) removing unnecessary context from CLAUDE.md."
        )
    elif status == CollapseStatus.CRITICAL:
        return (
            f"Context is critically full ({pct:.0f}% used, {remaining:,} tokens remaining). "
            "Strongly recommend: (1) running /compact immediately, "
            "(2) splitting work across multiple sessions, "
            "(3) reducing tool output verbosity."
        )
    else:
        return (
            f"Context has collapsed ({pct:.0f}% used). "
            "Quality degradation is likely. Start a new session with /clear "
            "or resume from the last compaction boundary."
        )


# ── Health history for trend detection ──

class HealthTracker:
    """Tracks context health over time to detect degradation trends."""

    def __init__(self, max_samples: int = 20) -> None:
        self._samples: list[float] = []
        self._max_samples = max_samples

    def record(self, token_count: int, max_tokens: int) -> None:
        """Record a health sample."""
        ratio = token_count / max_tokens if max_tokens > 0 else 0.0
        self._samples.append(ratio)
        if len(self._samples) > self._max_samples:
            self._samples = self._samples[-self._max_samples:]

    @property
    def trend(self) -> str:
        """Return the usage trend: 'rising', 'falling', or 'stable'."""
        if len(self._samples) < 3:
            return "stable"
        recent = self._samples[-3:]
        if recent[-1] > recent[0] + 0.05:
            return "rising"
        elif recent[-1] < recent[0] - 0.05:
            return "falling"
        else:
            return "stable"

    @property
    def current_ratio(self) -> float:
        """Return the most recent usage ratio, or 0.0."""
        return self._samples[-1] if self._samples else 0.0

    def reset(self) -> None:
        """Clear all recorded samples."""
        self._samples.clear()


class ContextCollapseComponent:
    """Agent-plane context health monitoring service.

    Monitors token usage relative to the model's context window and
    provides health status, recommendations, and trend detection.
    Integrates with the compaction system to trigger automatic
    compaction when context pressure is detected.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._tracker = HealthTracker()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        warning = cfg.get("warning_threshold", DEFAULT_WARNING_THRESHOLD)
        critical = cfg.get("critical_threshold", DEFAULT_CRITICAL_THRESHOLD)
        collapse = cfg.get("collapse_threshold", DEFAULT_COLLAPSE_THRESHOLD)

        service = {
            "check_health": lambda tc, mt=None: check_health(
                tc, mt,
                warning_threshold=warning,
                critical_threshold=critical,
                collapse_threshold=collapse,
            ),
            "get_recommendation": get_recommendation,
            "get_usage_ratio": get_usage_ratio,
            "get_context_window": get_context_window,
            "tracker": self._tracker,
            "CollapseStatus": CollapseStatus,
            "MODEL_CONTEXT_WINDOWS": MODEL_CONTEXT_WINDOWS,
        }
        dispose = ctx.parent.register("context_collapse", service)
        return dispose


component = ContextCollapseComponent()