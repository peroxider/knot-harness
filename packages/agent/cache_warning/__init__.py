"""Cache warning manager with LRU eviction for memory safety.

Provides a ``CacheWarning`` class that maintains a bounded cache of
cache warning states by source, with automatic eviction of the oldest
entry when the cache reaches capacity.

Designed to prevent memory leaks in long-running daemon/swarm sessions
where querySource might produce many unique source values.

Ported from ``clawcodex_ext/utils/cache_warning.py``.

Registered as ``ctx.cache_warning`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

MAX_SOURCE_ENTRIES = 10_000


@dataclass
class CacheWarningState:
    """State for a cache warning entry.

    Attributes:
        warned: Whether a warning has been issued for this source.
        count: Number of times this source has been seen.
    """

    warned: bool = False
    count: int = 0


class CacheWarning:
    """Cache warning manager with LRU-style eviction.

    Maintains an OrderedDict of cache warning states keyed by source string.
    When capacity is reached during an *insert* of a new source, the oldest
    entry (FIFO) is evicted before inserting the new entry. Updating an
    already-existing source does NOT trigger eviction.

    Note:
        This class is not thread-safe. Callers must ensure serialized access.
    """

    def __init__(self) -> None:
        self.cache_warning_state_by_source: OrderedDict[str, CacheWarningState] = OrderedDict()

    def update(self, source: str, state: CacheWarningState) -> None:
        """Update or insert a cache warning state for a source.

        If *source* already exists, the state is replaced in-place without
        affecting the eviction order. If *source* is new and the cache has
        reached capacity, the oldest entry is evicted first.
        """
        if source in self.cache_warning_state_by_source:
            self.cache_warning_state_by_source[source] = state
            return

        if len(self.cache_warning_state_by_source) >= MAX_SOURCE_ENTRIES:
            self.cache_warning_state_by_source.popitem(last=False)
        self.cache_warning_state_by_source[source] = state

    def get(self, source: str) -> Optional[CacheWarningState]:
        """Retrieve the cache warning state for a source."""
        return self.cache_warning_state_by_source.get(source)

    def reset_for_test(self) -> None:
        """Clear all entries from the cache (test isolation only)."""
        self.cache_warning_state_by_source.clear()


# ── Cordis Component ──


class CacheWarningComponent:
    """Agent-plane cache warning manager with LRU eviction.

    Provides ``CacheWarning``, ``CacheWarningState``, and
    ``MAX_SOURCE_ENTRIES`` for memory-safe cache warning tracking.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "CacheWarning": CacheWarning,
            "CacheWarningState": CacheWarningState,
            "MAX_SOURCE_ENTRIES": MAX_SOURCE_ENTRIES,
        }
        dispose = ctx.parent.register("cache_warning", service)
        return dispose


component = CacheWarningComponent()