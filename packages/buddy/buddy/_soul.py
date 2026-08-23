"""Deterministic soul generator — vendored from clawcodex."""
from __future__ import annotations
import time
from typing import Sequence
from ._types import StoredCompanion

NAME_PREFIXES: tuple[str, ...] = (
    "Byte", "Echo", "Glint", "Miso", "Nova",
    "Pixel", "Rune", "Static", "Vector", "Whisk",
)
NAME_SUFFIXES: tuple[str, ...] = (
    "bean", "bit", "bud", "dot", "ling",
    "loop", "moss", "patch", "puff", "spark",
)
PERSONALITIES: tuple[str, ...] = (
    "Curious and quietly encouraging",
    "A patient little watcher with strong debugging instincts",
    "Playful, observant, and suspicious of flaky tests",
    "Calm under pressure and fond of clean diffs",
    "A tiny terminal gremlin who likes successful builds",
)

def _fnv1a_32(s: str) -> int:
    h = 2166136261
    for c in s:
        h ^= ord(c)
        h = (h * 16777619) & 0xFFFFFFFF
    return h

def _pick_deterministic(items: Sequence[str], seed: str) -> str:
    return items[_fnv1a_32(seed) % len(items)]

def create_stored_companion(user_id: str) -> StoredCompanion:
    prefix = _pick_deterministic(NAME_PREFIXES, f"{user_id}:prefix")
    suffix = _pick_deterministic(NAME_SUFFIXES, f"{user_id}:suffix")
    personality = _pick_deterministic(PERSONALITIES, f"{user_id}:personality")
    return {
        "name": f"{prefix}{suffix}",
        "personality": f"{personality}.",
        "hatched_at": int(time.time() * 1000),
    }
