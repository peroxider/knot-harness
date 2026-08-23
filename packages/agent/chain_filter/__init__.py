"""Chain filter — parentUuid chain walker and byte-level pruner.

Provides transcript chain-walking for session resume, pruning dead
branches from forked/rewound conversations. Operates on raw bytes
and parsed dicts without parsing every JSON line.

Design:

    transcript.jsonl
        ↓ (raw bytes)
    walk_chain_before_parse()
        ↓ (filtered bytes — dead branches dropped)
    json.loads per line
        ↓ (message dicts)
    build_conversation_chain()
        ↓ (ordered active-chain messages)
    Session.load() / resume()

Ported from ``clawcodex_ext/agent/chain_filter.py``.

Registered as ``ctx.chain_filter`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


DEAD_BRANCH_RATIO: float = 0.5
ABS_SIZE_THRESHOLD: int = 10 * 1024
PARENT_UUID_TOKEN: bytes = b'"parentUuid":'


@dataclass
class ChainFilterResult:
    """Outcome of ``walk_chain_before_parse``.

    Attributes:
        raw_bytes: filtered transcript bytes (active-chain lines +
            session_init / session_snapshot).
        active_line_indices: zero-based line offsets of lines that
            survived the filter.
        skipped_line_indices: zero-based line offsets of dropped
            dead-branch lines.
        skipped: True when the gate short-circuited and no pruning
            was attempted.
        total_lines: total non-blank lines in the input.
        dead_branch_lines: number of lines classified as
            dead-branch by the chain walk.
    """

    raw_bytes: bytes
    active_line_indices: list[int] = field(default_factory=list)
    skipped_line_indices: list[int] = field(default_factory=list)
    skipped: bool = False
    total_lines: int = 0
    dead_branch_lines: int = 0

    @property
    def dead_branch_ratio(self) -> float:
        """Ratio of dead branches in the input (0.0 ~ 1.0)."""
        if self.total_lines <= 0:
            return 0.0
        return self.dead_branch_lines / self.total_lines


@dataclass
class ChainFilterConfig:
    """Tunable thresholds for ``walk_chain_before_parse``."""

    dead_branch_ratio: float | None = None
    abs_size_threshold: int | None = None

    def resolved(self) -> tuple[float, int]:
        return (
            self.dead_branch_ratio if self.dead_branch_ratio is not None else DEAD_BRANCH_RATIO,
            self.abs_size_threshold if self.abs_size_threshold is not None else ABS_SIZE_THRESHOLD,
        )


def walk_chain_before_parse(
    raw: bytes,
    *,
    config: ChainFilterConfig | None = None,
) -> ChainFilterResult:
    """Prune dead-branch lines from a transcript byte stream.

    Does **not** parse JSON. Scans for ``"parentUuid":`` tokens,
    builds a uuid → line-index map, then walks from the leaf back
    to the root. Lines not on the resulting chain are dropped.

    Metadata lines (``session_init`` / ``session_snapshot`` /
    ``cost_block``) are always preserved.
    """
    if not raw:
        return ChainFilterResult(raw_bytes=b"", skipped=True)

    ratio_threshold, size_threshold = (
        config.resolved() if config is not None else (DEAD_BRANCH_RATIO, ABS_SIZE_THRESHOLD)
    )

    if len(raw) < size_threshold:
        return ChainFilterResult(raw_bytes=raw, skipped=True)

    lines = raw.split(b"\n")
    while lines and not lines[-1]:
        lines.pop()

    total = len(lines)
    if total == 0:
        return ChainFilterResult(raw_bytes=raw, skipped=True)

    parent_indices: list[int] = []
    legacy_message_indices: set[int] = set()
    metadata_indices: set[int] = set()
    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        if PARENT_UUID_TOKEN in line:
            parent_indices.append(idx)
        elif b'"uuid"' in line:
            entry = _parse_line_safely(line)
            if entry is not None:
                uuid = entry.get("uuid")
                if isinstance(uuid, str) and uuid:
                    legacy_message_indices.add(idx)
        if _is_metadata_line(line):
            metadata_indices.add(idx)

    if not parent_indices:
        return ChainFilterResult(
            raw_bytes=raw,
            skipped=True,
            total_lines=total,
        )

    uuid_to_line: dict[str, int] = {}
    parent_uuids: dict[int, str | None] = {}
    for idx in parent_indices:
        entry = _parse_line_safely(lines[idx])
        if entry is None:
            continue
        uuid = entry.get("uuid")
        parent_uuid = entry.get("parentUuid")
        if not isinstance(uuid, str) or not uuid:
            continue
        uuid_to_line[uuid] = idx
        parent_uuids[idx] = parent_uuid if isinstance(parent_uuid, str) else None

    referenced_as_parent = set(parent_uuids.values()) - {None}
    leaf_candidates = [
        idx for uuid, idx in uuid_to_line.items() if uuid not in referenced_as_parent
    ]

    best_chain: set[int] = set()
    if leaf_candidates:
        leaf_idx = max(leaf_candidates)
        chain: set[int] = set()
        cursor = leaf_idx
        seen: set[int] = set()
        while cursor is not None and cursor not in seen:
            seen.add(cursor)
            if cursor not in parent_uuids:
                break
            chain.add(cursor)
            parent_uuid = parent_uuids.get(cursor)
            cursor = uuid_to_line.get(parent_uuid) if parent_uuid else None
        best_chain = chain | legacy_message_indices

    if not best_chain:
        return ChainFilterResult(
            raw_bytes=raw,
            skipped=True,
            total_lines=total,
        )

    chainable_lines = total - len(metadata_indices)
    dead_lines = max(0, chainable_lines - len(best_chain))
    dead_ratio = dead_lines / chainable_lines if chainable_lines > 0 else 0.0

    if dead_ratio < ratio_threshold:
        return ChainFilterResult(
            raw_bytes=raw,
            skipped=True,
            total_lines=total,
            dead_branch_lines=dead_lines,
        )

    active_set = best_chain | metadata_indices
    kept: list[bytes] = []
    skipped: list[int] = []
    for idx, line in enumerate(lines):
        if idx in active_set:
            kept.append(line)
        else:
            skipped.append(idx)
    out = b"\n".join(kept) + (b"\n" if kept else b"")

    return ChainFilterResult(
        raw_bytes=out,
        active_line_indices=sorted(idx for idx in best_chain),
        skipped_line_indices=skipped,
        skipped=False,
        total_lines=total,
        dead_branch_lines=dead_lines,
    )


def build_conversation_chain(
    messages: Iterable[dict[str, Any]],
    leaf_uuid: str | None = None,
) -> list[dict[str, Any]]:
    """Reconstruct an ordered active-chain list from message dicts.

    Walks from the leaf message back to the root via ``parentUuid``,
    then reverses the result for chronological order.
    """
    msg_list = list(messages)
    if not msg_list:
        return []

    by_uuid: dict[str, dict[str, Any]] = {}
    parent_of: dict[str, str | None] = {}
    for entry in msg_list:
        if not isinstance(entry, dict):
            continue
        uuid = entry.get("uuid")
        if not isinstance(uuid, str) or not uuid:
            continue
        by_uuid[uuid] = entry
        parent_uuid = entry.get("parentUuid")
        parent_of[uuid] = parent_uuid if isinstance(parent_uuid, str) else None

    if not by_uuid:
        return msg_list

    if not any(p is not None for p in parent_of.values()) and leaf_uuid is None:
        return msg_list

    leaf: str | None = leaf_uuid
    if leaf is None or leaf not in by_uuid:
        referenced = set(parent_of.values()) - {None}
        candidates = [u for u in by_uuid if u not in referenced]
        if not candidates:
            for entry in reversed(msg_list):
                if isinstance(entry, dict):
                    uuid = entry.get("uuid")
                    if isinstance(uuid, str) and uuid and uuid in by_uuid:
                        leaf = uuid
                        break
        else:
            for entry in reversed(msg_list):
                if not isinstance(entry, dict):
                    continue
                uuid = entry.get("uuid")
                if uuid in candidates:
                    leaf = uuid
                    break
            if leaf is None:
                leaf = candidates[0]

    if leaf is None or leaf not in by_uuid:
        return msg_list

    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor: str | None = leaf
    while cursor is not None and cursor not in seen:
        seen.add(cursor)
        entry = by_uuid.get(cursor)
        if entry is None:
            break
        chain.append(entry)
        cursor = parent_of.get(cursor)
    chain.reverse()
    return chain


def filter_active_chain_messages(
    entries: Sequence[dict[str, Any]],
    *,
    config: ChainFilterConfig | None = None,
) -> list[dict[str, Any]]:
    """High-level helper: prune dead branches and rebuild the chain.

    Combines ``walk_chain_before_parse`` and
    ``build_conversation_chain`` into a single call.
    """
    if not entries:
        return []

    raw = (
        "\n".join(
            json.dumps(entry, ensure_ascii=False) for entry in entries if isinstance(entry, dict)
        ).encode("utf-8")
        + b"\n"
    )

    result = walk_chain_before_parse(raw, config=config)

    if result.skipped:
        return build_conversation_chain(entries)

    filtered_entries: list[dict[str, Any]] = []
    for line in result.raw_bytes.split(b"\n"):
        if not line.strip():
            continue
        try:
            filtered_entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    return build_conversation_chain(filtered_entries)


# --- Private helpers ----------------------------------------------------


def _is_metadata_line(line: bytes) -> bool:
    for marker in (
        b'"type": "session_init"',
        b'"type":"session_init"',
        b'"type": "session_snapshot"',
        b'"type":"session_snapshot"',
        b'"type": "cost_block"',
        b'"type":"cost_block"',
    ):
        if marker in line:
            return True
    return False


def _parse_line_safely(line: bytes) -> dict[str, Any] | None:
    try:
        entry = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(entry, dict):
        return None
    return entry


# ── Cordis Component ──


class ChainFilterComponent:
    """Agent-plane transcript chain filter utilities.

    Provides ``walk_chain_before_parse``, ``build_conversation_chain``,
    ``filter_active_chain_messages``, ``ChainFilterResult``,
    ``ChainFilterConfig``, and related constants.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "walk_chain_before_parse": walk_chain_before_parse,
            "build_conversation_chain": build_conversation_chain,
            "filter_active_chain_messages": filter_active_chain_messages,
            "ChainFilterResult": ChainFilterResult,
            "ChainFilterConfig": ChainFilterConfig,
            "DEAD_BRANCH_RATIO": DEAD_BRANCH_RATIO,
            "ABS_SIZE_THRESHOLD": ABS_SIZE_THRESHOLD,
            "PARENT_UUID_TOKEN": PARENT_UUID_TOKEN,
        }
        dispose = ctx.parent.register("chain_filter", service)
        return dispose


component = ChainFilterComponent()