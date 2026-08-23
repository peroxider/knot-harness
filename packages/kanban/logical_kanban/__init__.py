"""Logical Kanban: Kanban-style task management for the agent.

Provides a Kanban board system with columns, cards, WIP limits, and
flow metrics. Tracks task progress through a visual workflow with
blocking detection, priority ordering, and lead/cycle time analytics.

Registered as ``ctx.logical_kanban`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class KanbanColumn(Enum):
    """Standard Kanban workflow columns."""

    BACKLOG = "backlog"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    DONE = "done"
    BLOCKED = "blocked"

    @classmethod
    def active_columns(cls) -> list[KanbanColumn]:
        """Columns that represent active (non-terminal) work."""
        return [cls.BACKLOG, cls.TODO, cls.IN_PROGRESS, cls.REVIEW, cls.BLOCKED]

    @classmethod
    def terminal_columns(cls) -> list[KanbanColumn]:
        """Columns that represent completed work."""
        return [cls.DONE]


class Priority(Enum):
    """Card priority levels."""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"

    @property
    def weight(self) -> int:
        _weights = {Priority.CRITICAL: 0, Priority.HIGH: 1, Priority.MEDIUM: 2, Priority.LOW: 3}
        return _weights[self]


@dataclass
class KanbanCard:
    """A single task card on the Kanban board.

    Parameters:
        id: Unique card identifier.
        title: Short card title.
        description: Detailed description.
        column: Current workflow column.
        priority: Card priority.
        tags: Searchable tags.
        assignee: Who is working on this card.
        created_at: ISO UTC creation timestamp.
        updated_at: ISO UTC last modification timestamp.
        started_at: When the card moved to IN_PROGRESS (ISO UTC).
        completed_at: When the card moved to DONE (ISO UTC).
        blocked_reason: Why the card is blocked (if in BLOCKED column).
        order: Sort order within the column (lower = first).
        metadata: Arbitrary key-value data attached to the card.
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    title: str = ""
    description: str = ""
    column: KanbanColumn = KanbanColumn.BACKLOG
    priority: Priority = Priority.MEDIUM
    tags: list[str] = field(default_factory=list)
    assignee: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    started_at: str = ""
    completed_at: str = ""
    blocked_reason: str = ""
    order: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def lead_time_days(self) -> float | None:
        """Days from creation to completion. None if not completed."""
        if not self.completed_at:
            return None
        try:
            created = datetime.fromisoformat(self.created_at)
            completed = datetime.fromisoformat(self.completed_at)
            delta = completed.replace(tzinfo=timezone.utc) - created.replace(tzinfo=timezone.utc)
            return round(delta.total_seconds() / 86400, 2)
        except Exception:
            return None

    @property
    def cycle_time_days(self) -> float | None:
        """Days from start (IN_PROGRESS) to completion. None if not started/completed."""
        if not self.started_at or not self.completed_at:
            return None
        try:
            started = datetime.fromisoformat(self.started_at)
            completed = datetime.fromisoformat(self.completed_at)
            delta = completed.replace(tzinfo=timezone.utc) - started.replace(tzinfo=timezone.utc)
            return round(delta.total_seconds() / 86400, 2)
        except Exception:
            return None

    @property
    def age_days(self) -> float:
        """Days since creation."""
        try:
            created = datetime.fromisoformat(self.created_at)
            delta = datetime.now(timezone.utc) - created.replace(tzinfo=timezone.utc)
            return round(delta.total_seconds() / 86400, 2)
        except Exception:
            return 0.0


class KanbanBoard:
    """A Kanban board managing cards across workflow columns.

    Supports card creation, column movement with WIP limits, priority
    ordering, blocking/unblocking, and flow metrics (lead time, cycle
    time, cumulative flow).
    """

    def __init__(self, wip_limits: dict[str, int] | None = None) -> None:
        self._cards: dict[str, KanbanCard] = {}
        self._wip_limits: dict[str, int] = wip_limits or {
            KanbanColumn.IN_PROGRESS.value: 5,
            KanbanColumn.REVIEW.value: 3,
        }
        self._column_order: list[KanbanColumn] = [
            KanbanColumn.BACKLOG,
            KanbanColumn.TODO,
            KanbanColumn.IN_PROGRESS,
            KanbanColumn.REVIEW,
            KanbanColumn.DONE,
            KanbanColumn.BLOCKED,
        ]

    def create_card(
        self,
        title: str,
        description: str = "",
        priority: Priority | str = Priority.MEDIUM,
        tags: list[str] | None = None,
        assignee: str = "",
        column: KanbanColumn | str = KanbanColumn.BACKLOG,
        metadata: dict[str, Any] | None = None,
    ) -> KanbanCard:
        """Create a new card and add it to the board."""
        if isinstance(priority, str):
            priority = Priority(priority)
        if isinstance(column, str):
            column = KanbanColumn(column)

        card = KanbanCard(
            title=title,
            description=description,
            column=column,
            priority=priority,
            tags=tags or [],
            assignee=assignee,
            order=self._next_order(column),
            metadata=metadata or {},
        )
        self._cards[card.id] = card
        logger.debug("Created kanban card '%s' [%s] in %s", title, card.id, column.value)
        return card

    def get_card(self, card_id: str) -> KanbanCard | None:
        """Get a card by ID."""
        return self._cards.get(card_id)

    def move_card(
        self,
        card_id: str,
        to_column: KanbanColumn | str,
        blocked_reason: str = "",
    ) -> KanbanCard | None:
        """Move a card to a new column. Returns the updated card or None.

        When moving to BLOCKED, provide blocked_reason. When moving to
        IN_PROGRESS, started_at is set. When moving to DONE, completed_at
        is set. WIP limits are checked for IN_PROGRESS and REVIEW.
        """
        card = self._cards.get(card_id)
        if card is None:
            return None

        if isinstance(to_column, str):
            to_column = KanbanColumn(to_column)

        if to_column == card.column:
            return card

        # Check WIP limits
        if to_column.value in self._wip_limits:
            current_count = self._count_in_column(to_column)
            limit = self._wip_limits[to_column.value]
            if current_count >= limit:
                logger.warning(
                    "WIP limit reached for %s (%d/%d)",
                    to_column.value, current_count, limit,
                )
                return None

        old_column = card.column
        card.column = to_column
        card.updated_at = datetime.now(timezone.utc).isoformat()
        card.order = self._next_order(to_column)

        if to_column == KanbanColumn.IN_PROGRESS and not card.started_at:
            card.started_at = datetime.now(timezone.utc).isoformat()
        elif to_column == KanbanColumn.DONE:
            card.completed_at = datetime.now(timezone.utc).isoformat()
        elif to_column == KanbanColumn.BLOCKED:
            card.blocked_reason = blocked_reason
        elif old_column == KanbanColumn.BLOCKED:
            card.blocked_reason = ""

        logger.debug("Moved card '%s' from %s → %s", card.title, old_column.value, to_column.value)
        return card

    def update_card(
        self,
        card_id: str,
        *,
        title: str | None = None,
        description: str | None = None,
        priority: Priority | str | None = None,
        tags: list[str] | None = None,
        assignee: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> KanbanCard | None:
        """Update card fields. Returns the updated card or None."""
        card = self._cards.get(card_id)
        if card is None:
            return None

        if title is not None:
            card.title = title
        if description is not None:
            card.description = description
        if priority is not None:
            if isinstance(priority, str):
                priority = Priority(priority)
            card.priority = priority
        if tags is not None:
            card.tags = tags
        if assignee is not None:
            card.assignee = assignee
        if metadata is not None:
            card.metadata = metadata
        card.updated_at = datetime.now(timezone.utc).isoformat()
        return card

    def delete_card(self, card_id: str) -> bool:
        """Delete a card. Returns True if it existed."""
        if card_id in self._cards:
            del self._cards[card_id]
            return True
        return False

    def get_column(
        self,
        column: KanbanColumn | str,
        sort_by_priority: bool = True,
    ) -> list[KanbanCard]:
        """Get all cards in a column, optionally sorted by priority then order."""
        if isinstance(column, str):
            column = KanbanColumn(column)

        cards = [c for c in self._cards.values() if c.column == column]
        if sort_by_priority:
            cards.sort(key=lambda c: (c.priority.weight, c.order))
        else:
            cards.sort(key=lambda c: c.order)
        return cards

    def get_board_summary(self) -> dict[str, Any]:
        """Return a summary of the entire board."""
        columns: dict[str, int] = {}
        for col in KanbanColumn:
            columns[col.value] = self._count_in_column(col)

        total = len(self._cards)
        blocked = self._count_in_column(KanbanColumn.BLOCKED)
        done = self._count_in_column(KanbanColumn.DONE)

        return {
            "total_cards": total,
            "columns": columns,
            "blocked_count": blocked,
            "done_count": done,
            "active_count": total - done,
            "wip_limits": dict(self._wip_limits),
        }

    def get_metrics(self) -> dict[str, Any]:
        """Compute flow metrics: lead time, cycle time, throughput."""
        done_cards = self.get_column(KanbanColumn.DONE)
        lead_times = [c.lead_time_days for c in done_cards if c.lead_time_days is not None]
        cycle_times = [c.cycle_time_days for c in done_cards if c.cycle_time_days is not None]

        avg_lead = round(sum(lead_times) / len(lead_times), 2) if lead_times else 0.0
        avg_cycle = round(sum(cycle_times) / len(cycle_times), 2) if cycle_times else 0.0

        # Count cards completed in the last 7 days
        now = datetime.now(timezone.utc)
        recent_done = 0
        for c in done_cards:
            if c.completed_at:
                try:
                    completed = datetime.fromisoformat(c.completed_at)
                    if (now - completed.replace(tzinfo=timezone.utc)).days <= 7:
                        recent_done += 1
                except Exception:
                    pass

        # Aging WIP: cards in progress for more than 3 days
        aging_wip = [
            c.id for c in self._cards.values()
            if c.column in (KanbanColumn.IN_PROGRESS, KanbanColumn.REVIEW)
            and c.age_days > 3
        ]

        return {
            "average_lead_time_days": avg_lead,
            "average_cycle_time_days": avg_cycle,
            "completed_last_7_days": recent_done,
            "aging_wip_count": len(aging_wip),
            "aging_wip_ids": aging_wip,
            "wip_count": self._count_in_column(KanbanColumn.IN_PROGRESS),
            "blocked_count": self._count_in_column(KanbanColumn.BLOCKED),
        }

    def search_cards(
        self,
        query: str = "",
        column: KanbanColumn | str | None = None,
        priority: Priority | str | None = None,
        tag: str = "",
        assignee: str = "",
        limit: int = 50,
    ) -> list[KanbanCard]:
        """Search cards by text, column, priority, tag, or assignee."""
        if isinstance(column, str):
            column = KanbanColumn(column) if column else None
        if isinstance(priority, str):
            priority = Priority(priority) if priority else None

        query_lower = query.lower()
        results = []
        for card in self._cards.values():
            if column is not None and card.column != column:
                continue
            if priority is not None and card.priority != priority:
                continue
            if tag and tag not in card.tags:
                continue
            if assignee and card.assignee != assignee:
                continue
            if query_lower:
                if query_lower not in card.title.lower() and query_lower not in card.description.lower():
                    continue
            results.append(card)

        results.sort(key=lambda c: (c.priority.weight, c.updated_at), reverse=False)
        return results[:limit]

    def set_wip_limit(self, column: KanbanColumn | str, limit: int) -> None:
        """Set the WIP limit for a column."""
        if isinstance(column, str):
            column = KanbanColumn(column)
        self._wip_limits[column.value] = limit

    def clear(self) -> None:
        """Remove all cards from the board."""
        self._cards.clear()

    def _count_in_column(self, column: KanbanColumn) -> int:
        return sum(1 for c in self._cards.values() if c.column == column)

    def _next_order(self, column: KanbanColumn) -> int:
        existing = [c.order for c in self._cards.values() if c.column == column]
        return max(existing) + 1 if existing else 0


class LogicalKanbanComponent:
    """Agent-plane Kanban board service.

    Provides Kanban-style task management with columns, WIP limits,
    priority ordering, and flow metrics. Cards track progress through
    a configurable workflow.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._board: KanbanBoard | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        wip_limits = cfg.get("wip_limits", None)
        self._board = KanbanBoard(wip_limits=wip_limits)

        service = {
            "create_card": self._board.create_card,
            "get_card": self._board.get_card,
            "move_card": self._board.move_card,
            "update_card": self._board.update_card,
            "delete_card": self._board.delete_card,
            "get_column": self._board.get_column,
            "get_board_summary": self._board.get_board_summary,
            "get_metrics": self._board.get_metrics,
            "search_cards": self._board.search_cards,
            "set_wip_limit": self._board.set_wip_limit,
            "clear": self._board.clear,
            "KanbanCard": KanbanCard,
            "KanbanColumn": KanbanColumn,
            "Priority": Priority,
        }
        dispose = ctx.parent.register("logical_kanban", service)
        return dispose


component = LogicalKanbanComponent()