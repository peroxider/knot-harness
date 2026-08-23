"""Buddy companion — cordis plugin.

Virtual pet companion for the CLI agent. Provides deterministic companion
generation, ASCII sprite rendering, system-prompt injection, and a per-turn
observer that reacts to buddy-related keywords.

Registered as ``ctx.buddy`` on the Agent plane.

Config keys:
    enabled: whether to activate (default True)
    companion_muted: silence the companion (default False)
    user_id: deterministic seed for companion generation
    companion: stored companion data (name, personality, hatched_at)

inject = ["parent"]
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class BuddyComponent:
    """Agent-plane buddy companion service.

    inject = ["parent"]
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", True):
            return lambda: None

        from ._companion import set_config, get_companion, companion_user_id, roll, roll_with_seed
        from ._soul import create_stored_companion
        from ._sprites import render_sprite, render_face, sprite_frame_count
        from ._prompt import (
            build_companion_intro_attachment,
            companion_intro_text,
            format_companion_intro_attachments,
        )
        from ._observer import fire_companion_observer
        from ._feature import is_buddy_enabled
        from ._types import Companion, CompanionBones, Species

        # Seed the companion module with config
        set_config(cfg)

        dispose = ctx.parent.register("buddy", {
            "available": True,
            "get_companion": get_companion,
            "companion_user_id": companion_user_id,
            "roll": roll,
            "roll_with_seed": roll_with_seed,
            "create_stored_companion": create_stored_companion,
            "render_sprite": render_sprite,
            "render_face": render_face,
            "sprite_frame_count": sprite_frame_count,
            "build_companion_intro_attachment": build_companion_intro_attachment,
            "companion_intro_text": companion_intro_text,
            "format_companion_intro_attachments": format_companion_intro_attachments,
            "fire_companion_observer": fire_companion_observer,
            "is_buddy_enabled": is_buddy_enabled,
            "Companion": Companion,
            "CompanionBones": CompanionBones,
            "Species": Species,
            "config": cfg,
        })
        ctx.effect(dispose)
        logger.info("Buddy companion registered")
        return dispose


component = BuddyComponent()
