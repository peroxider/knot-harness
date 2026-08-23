"""Per-turn companion observer — vendored from clawcodex."""
from __future__ import annotations
from typing import Any, Callable, Iterable, Sequence
from ._companion import get_companion, _get_config

_DIRECT_REPLIES: tuple[str, ...] = (
    "I am observing.", "I am helping from the corner.",
    "I saw that.", "Still here.", "Watching closely.",
)
_PET_REPLIES: tuple[str, ...] = (
    "happy chirp", "tiny victory dance", "quietly approves",
    "wiggles with joy", "looks pleased",
)

def _fnv1a_32(s: str) -> int:
    h = 2166136261
    for c in s:
        h ^= ord(c)
        h = (h * 16777619) & 0xFFFFFFFF
    return h

def _pick_deterministic(items: Sequence[str], seed: str) -> str:
    return items[_fnv1a_32(seed) % len(items)]

def _get_last_user_text(messages: Iterable[Any]) -> str | None:
    last_user = None
    for msg in messages:
        m_type = getattr(msg, "type", None)
        if m_type is None and isinstance(msg, dict):
            m_type = msg.get("type")
        if m_type == "user":
            last_user = msg
    if last_user is None:
        return None
    content = getattr(last_user, "content", None)
    if content is None and isinstance(last_user, dict):
        content = last_user.get("content")
    if isinstance(content, str):
        stripped = content.strip()
        return stripped if stripped else None
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    parts.append(str(block.get("text", "")))
            else:
                btype = getattr(block, "type", None)
                if btype == "text":
                    parts.append(str(getattr(block, "text", "")))
        joined = " ".join(parts).strip()
        return joined if joined else None
    return None

def fire_companion_observer(
    messages: Iterable[Any],
    on_reaction: Callable[[str | None], None],
) -> None:
    companion = get_companion()
    if companion is None:
        return
    if _get_config().get("companion_muted", False):
        return
    text = _get_last_user_text(messages)
    if not text:
        return
    lower = text.lower()
    companion_name_lower = companion.name.lower()
    if "/buddy" in lower:
        on_reaction(_pick_deterministic(_PET_REPLIES, text + companion.name))
        return
    if companion_name_lower in lower or "buddy" in lower or "companion" in lower:
        reply = _pick_deterministic(_DIRECT_REPLIES, text + companion.personality)
        on_reaction(f"{companion.name}: {reply}")
