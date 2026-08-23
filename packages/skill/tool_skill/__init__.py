"""Agent tool: skill invocation.

Registered as tool: skill.
"""

from __future__ import annotations

from typing import Any


class ToolSkillComponent:
    inject = ["tools", "skills"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def skill(name: str, args: str = "", **kwargs: Any) -> dict[str, Any]:
            try:
                skill_def = ctx.skills.get(name)
                return {"ok": True, "skill": name, "description": skill_def.description,
                        "content": skill_def.content[:500]}
            except KeyError:
                return {"ok": False, "error": f"skill {name!r} not found"}

        return ctx.tools.register("skill", skill)


component = ToolSkillComponent()