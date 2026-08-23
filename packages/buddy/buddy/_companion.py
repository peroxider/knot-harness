"""Companion rolls + identity — vendored from clawcodex, adapted for cordis.

Uses a config dict instead of ``src.config.load_config()``. The config is
provided by the cordis plugin at apply() time and stored as a module-level
variable via ``set_config()``.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Callable, Sequence, TypeVar

from ._types import (
    EYES, HATS, RARITIES, RARITY_WEIGHTS, SPECIES, STAT_NAMES,
    CompanionBones, Companion, Eye, Hat, Rarity, Species, StatName,
)

SALT = "friend-2026-401"

# Module-level config, set by the cordis plugin
_config: dict = {}

def set_config(cfg: dict) -> None:
    """Set the module-level config dict. Called by the cordis plugin."""
    global _config
    _config = cfg

def _get_config() -> dict:
    return _config


# --- Hash + PRNG ---

def _hash_string(s: str) -> int:
    h = 2166136261
    for c in s:
        h ^= ord(c)
        h = (h * 16777619) & 0xFFFFFFFF
    return h

def _mulberry32(seed: int) -> Callable[[], float]:
    a = seed & 0xFFFFFFFF
    def rng() -> float:
        nonlocal a
        a = (a + 0x6D2B79F5) & 0xFFFFFFFF
        t = ((a ^ (a >> 15)) * (1 | a)) & 0xFFFFFFFF
        old_t = t
        inner = ((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF
        t = ((t + inner) & 0xFFFFFFFF) ^ old_t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0
    return rng


# --- Roll ---

@dataclass(frozen=True)
class Roll:
    bones: CompanionBones
    inspiration_seed: int

_T = TypeVar("_T")

def _pick(rng: Callable[[], float], items: Sequence[_T]) -> _T:
    return items[int(rng() * len(items))]

_RARITY_FLOOR: dict[Rarity, int] = {
    "common": 5, "uncommon": 15, "rare": 25, "epic": 35, "legendary": 50,
}

def _roll_rarity(rng: Callable[[], float]) -> Rarity:
    total = sum(RARITY_WEIGHTS.values())
    roll_val = rng() * total
    for r in RARITIES:
        roll_val -= RARITY_WEIGHTS[r]
        if roll_val < 0:
            return r
    return "common"

def _roll_stats(rng: Callable[[], float], rarity: Rarity) -> dict[StatName, int]:
    floor = _RARITY_FLOOR[rarity]
    peak = _pick(rng, STAT_NAMES)
    dump = _pick(rng, STAT_NAMES)
    while dump == peak:
        dump = _pick(rng, STAT_NAMES)
    out: dict[StatName, int] = {}
    for name in STAT_NAMES:
        if name == peak:
            out[name] = min(100, floor + 50 + int(rng() * 30))
        elif name == dump:
            out[name] = max(1, floor - 10 + int(rng() * 15))
        else:
            out[name] = floor + int(rng() * 40)
    return out

def _roll_from(rng: Callable[[], float]) -> Roll:
    rarity = _roll_rarity(rng)
    species: Species = _pick(rng, SPECIES)
    eye: Eye = _pick(rng, EYES)
    hat: Hat = "none" if rarity == "common" else _pick(rng, HATS)
    shiny = rng() < 0.01
    stats = _roll_stats(rng, rarity)
    bones = CompanionBones(rarity=rarity, species=species, eye=eye, hat=hat, shiny=shiny, stats=stats)
    return Roll(bones=bones, inspiration_seed=int(rng() * 1_000_000_000))

_roll_cache: tuple[str, Roll] | None = None

def roll(user_id: str) -> Roll:
    global _roll_cache
    key = user_id + SALT
    if _roll_cache is not None and _roll_cache[0] == key:
        return _roll_cache[1]
    val = _roll_from(_mulberry32(_hash_string(key)))
    _roll_cache = (key, val)
    return val

def roll_with_seed(seed: str) -> Roll:
    return _roll_from(_mulberry32(_hash_string(seed)))


# --- User ID + companion ---

def _get_or_create_user_id() -> str:
    cfg = _get_config()
    existing = cfg.get("user_id")
    if isinstance(existing, str) and existing:
        return existing
    new_id = secrets.token_hex(32)
    cfg["user_id"] = new_id
    return new_id

def companion_user_id() -> str:
    return _get_or_create_user_id()

def get_companion() -> Companion | None:
    cfg = _get_config()
    stored = cfg.get("companion")
    if not isinstance(stored, dict):
        return None
    bones = roll(companion_user_id()).bones
    return Companion(
        name=stored.get("name", ""),
        personality=stored.get("personality", ""),
        hatched_at=int(stored.get("hatched_at", 0)),
        rarity=bones.rarity,
        species=bones.species,
        eye=bones.eye,
        hat=bones.hat,
        shiny=bones.shiny,
        stats=dict(bones.stats),
    )
