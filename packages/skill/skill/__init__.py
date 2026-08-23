"""Agent skill registry: manages loaded skill definitions.

Registered as ``ctx.skills`` on the Agent plane. Skills are discovered
from the filesystem and injected into the system prompt.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class SkillDefinition:
    """A loaded skill with name, description, and content."""

    def __init__(self, name: str, description: str, content: str, path: str = "") -> None:
        self.name = name
        self.description = description
        self.content = content
        self.path = path


class SkillRegistry:
    """Registry of loaded skills."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillDefinition] = {}

    def register(self, skill: SkillDefinition) -> Any:
        self._skills[skill.name] = skill

        def dispose() -> None:
            self._skills.pop(skill.name, None)

        return dispose

    def get(self, name: str) -> SkillDefinition:
        return self._skills[name]

    def list(self) -> list[str]:
        return sorted(self._skills)

    def list_definitions(self) -> list[SkillDefinition]:
        return list(self._skills.values())


class SkillComponent:
    """Skill system component.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._registry = SkillRegistry()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        skills_dir = cfg.get("skills_dir", os.path.join(os.getcwd(), ".claude", "skills"))

        if os.path.isdir(skills_dir):
            for entry in Path(skills_dir).iterdir():
                if entry.is_dir():
                    skill_md = entry / "skill.md"
                    if skill_md.exists():
                        content = skill_md.read_text(encoding="utf-8")
                        name = entry.name
                        description = content.split("\n")[0] if content else name
                        self._registry.register(
                            SkillDefinition(name=name, description=description, content=content, path=str(skill_md))
                        )

        dispose = ctx.parent.register("skills", self._registry)
        ctx.effect(dispose)
        return dispose

    @staticmethod
    def make_definition(name: str, description: str, content: str, path: str = "") -> SkillDefinition:
        """Create a SkillDefinition — convenience for other plugins."""
        return SkillDefinition(name=name, description=description, content=content, path=path)


component = SkillComponent()