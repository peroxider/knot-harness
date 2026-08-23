"""Companion-intro attachment + system-prompt text — vendored from clawcodex."""
from __future__ import annotations
from typing import Any, Iterable
from ._companion import get_companion, _get_config
from ._feature import is_buddy_enabled

def companion_intro_text(name: str, species: str) -> str:
    return (
        f"# Companion\n\n"
        f"A small {species} named {name} sits beside the user's input box "
        f"and occasionally comments in a speech bubble. You're not {name} — "
        f"it's a separate watcher.\n\n"
        f"When the user addresses {name} directly (by name), its bubble "
        f"will answer. Your job in that moment is to stay out of the way: "
        f"respond in ONE line or less, or just answer any part of the "
        f"message meant for you. Don't explain that you're not {name} — "
        f"they know. Don't narrate what {name} might say — the bubble "
        f"handles that."
    )

def build_companion_intro_attachment(messages: Iterable[Any] | None) -> list[dict[str, Any]]:
    if not is_buddy_enabled():
        return []
    companion = get_companion()
    if companion is None:
        return []
    if _get_config().get("companion_muted", False):
        return []
    for msg in messages or []:
        try:
            for att in getattr(msg, "attachments", []) or []:
                if not isinstance(att, dict):
                    continue
                if att.get("kind") == "companion_intro" and att.get("name") == companion.name:
                    return []
        except Exception:
            continue
    return [{"kind": "companion_intro", "name": companion.name, "species": companion.species}]

def format_companion_intro_attachments(attachments: list[dict[str, Any]]) -> str:
    blocks: list[str] = []
    for att in attachments:
        if not isinstance(att, dict):
            continue
        if att.get("kind") != "companion_intro":
            continue
        text = companion_intro_text(att.get("name", ""), att.get("species", ""))
        blocks.append(f"<system-reminder>\n{text}\n</system-reminder>")
    return "\n\n".join(blocks)
