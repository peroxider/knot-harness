"""Buddy companion types — vendored from clawcodex."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

Rarity = Literal["common", "uncommon", "rare", "epic", "legendary"]
RARITIES: tuple[Rarity, ...] = ("common", "uncommon", "rare", "epic", "legendary")

Species = Literal[
    "duck", "goose", "blob", "cat", "dragon", "octopus", "owl",
    "penguin", "turtle", "snail", "ghost", "axolotl", "capybara",
    "cactus", "robot", "rabbit", "mushroom", "chonk",
]
SPECIES: tuple[Species, ...] = (
    "duck", "goose", "blob", "cat", "dragon", "octopus", "owl",
    "penguin", "turtle", "snail", "ghost", "axolotl", "capybara",
    "cactus", "robot", "rabbit", "mushroom", "chonk",
)

Eye = Literal["·", "✦", "×", "◉", "@", "°"]
EYES: tuple[Eye, ...] = ("·", "✦", "×", "◉", "@", "°")

Hat = Literal["none", "crown", "tophat", "propeller", "halo", "wizard", "beanie", "tinyduck"]
HATS: tuple[Hat, ...] = ("none", "crown", "tophat", "propeller", "halo", "wizard", "beanie", "tinyduck")

StatName = Literal["DEBUGGING", "PATIENCE", "CHAOS", "WISDOM", "SNARK"]
STAT_NAMES: tuple[StatName, ...] = ("DEBUGGING", "PATIENCE", "CHAOS", "WISDOM", "SNARK")

@dataclass(frozen=True)
class CompanionBones:
    rarity: Rarity
    species: Species
    eye: Eye
    hat: Hat
    shiny: bool
    stats: dict[StatName, int]

class CompanionSoul(TypedDict):
    name: str
    personality: str

class StoredCompanion(TypedDict):
    name: str
    personality: str
    hatched_at: int

@dataclass(frozen=True)
class Companion:
    name: str
    personality: str
    hatched_at: int
    rarity: Rarity
    species: Species
    eye: Eye
    hat: Hat
    shiny: bool
    stats: dict[StatName, int]

RARITY_WEIGHTS: dict[Rarity, int] = {
    "common": 60, "uncommon": 25, "rare": 10, "epic": 4, "legendary": 1,
}
RARITY_STARS: dict[Rarity, str] = {
    "common": "★", "uncommon": "★★", "rare": "★★★",
    "epic": "★★★★", "legendary": "★★★★★",
}
RARITY_COLORS: dict[Rarity, str] = {
    "common": "text_muted", "uncommon": "success", "rare": "primary",
    "epic": "secondary", "legendary": "warning",
}
