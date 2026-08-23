"""Agent persona: defines the agent's identity and base system prompt.

Registered as ``ctx.persona`` on the Agent plane. The persona text is
injected into the system prompt assembly.
"""

from __future__ import annotations

from typing import Any


class PersonaComponent:
    """Agent identity and base system prompt section.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self.text = "You are a coding agent powered by knot-harness."

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self.text = cfg.get("text", self.text)
        dispose = ctx.parent.register("persona", self)
        ctx.effect(dispose)
        return dispose


component = PersonaComponent()