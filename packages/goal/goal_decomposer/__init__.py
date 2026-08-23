"""Goal decomposer — breaks complex objectives into sub-goals.

Provides structured decomposition of large agent objectives into smaller,
independently trackable sub-goals. Uses pattern-based strategies (checklists,
numbered items, comma-separated lists) without requiring LLM calls.

Registered as ``ctx.goal_decomposer`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import re
from typing import Any

# ── Decomposition strategies ──

_CHECKLIST_PATTERN = re.compile(
    r"^\s*[-*+]\s*\[[\sx]?\]\s*(.+)$",
    re.MULTILINE,
)

_NUMBERED_PATTERN = re.compile(
    r"^\s*\d+[.)]\s+(.+)$",
    re.MULTILINE,
)

_COMMA_LIST_PATTERN = re.compile(
    r',\s*(?=(?:[^"]*"[^"]*")*[^"]*$)'
)

_SEMICOLON_LIST_PATTERN = re.compile(
    r';\s*(?=(?:[^"]*"[^"]*")*[^"]*$)'
)


def _extract_checklist(objective: str) -> list[str]:
    """Extract sub-goals from a markdown-style checklist."""
    items = [
        m.group(1).strip()
        for m in _CHECKLIST_PATTERN.finditer(objective)
        if m.group(1).strip()
    ]
    return items


def _extract_numbered(objective: str) -> list[str]:
    """Extract sub-goals from a numbered list."""
    items = [
        m.group(1).strip()
        for m in _NUMBERED_PATTERN.finditer(objective)
        if m.group(1).strip()
    ]
    return items


def _split_sentences(objective: str) -> list[str]:
    """Split on commas or semicolons if the result looks like a list."""
    # Try comma splitting first
    comma_parts = _COMMA_LIST_PATTERN.split(objective)
    if len(comma_parts) >= 3:
        items = [p.strip() for p in comma_parts if p.strip()]
        if all(len(item) > 10 for item in items):
            return items

    # Try semicolon splitting
    semi_parts = _SEMICOLON_LIST_PATTERN.split(objective)
    if len(semi_parts) >= 2:
        items = [p.strip() for p in semi_parts if p.strip()]
        if all(len(item) > 10 for item in items):
            return items

    return []


def _split_newlines(objective: str) -> list[str]:
    """Split on newlines, treating each non-empty line as a sub-goal."""
    lines = [
        line.strip().lstrip("-*+ ").strip()
        for line in objective.split("\n")
        if line.strip()
    ]
    return [line for line in lines if len(line) > 5]


def decompose(objective: str, *, max_items: int = 8) -> list[str]:
    """Break a complex objective into sub-goals.

    Tries multiple strategies in order: checklists, numbered lists,
    comma/semicolon separation, and newline splitting. Returns the first
    strategy that produces at least 2 items.

    If no strategy yields multiple items, returns the original objective
    as a single-item list.
    """
    if not objective or not objective.strip():
        return []

    strategies = [
        ("checklist", _extract_checklist),
        ("numbered", _extract_numbered),
        ("comma_or_semicolon", _split_sentences),
        ("newlines", _split_newlines),
    ]

    for name, strategy in strategies:
        items = strategy(objective)
        if len(items) >= 2:
            return items[:max_items]

    return [objective.strip()]


def get_strategy(objective: str) -> str:
    """Return the name of the decomposition strategy that would be used.

    Returns one of: ``checklist``, ``numbered``, ``comma_or_semicolon``,
    ``newlines``, or ``none`` (single item).
    """
    if not objective or not objective.strip():
        return "none"

    strategies = [
        ("checklist", _extract_checklist),
        ("numbered", _extract_numbered),
        ("comma_or_semicolon", _split_sentences),
        ("newlines", _split_newlines),
    ]

    for name, strategy in strategies:
        items = strategy(objective)
        if len(items) >= 2:
            return name

    return "none"


class GoalDecomposerComponent:
    """Agent-plane goal decomposition service.

    Breaks complex objectives into smaller, independently trackable
    sub-goals using pattern-based strategies. Integrates with the
    goal tracker to enable hierarchical goal management.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "decompose": decompose,
            "get_strategy": get_strategy,
        }
        dispose = ctx.parent.register("goal_decomposer", service)
        return dispose


component = GoalDecomposerComponent()