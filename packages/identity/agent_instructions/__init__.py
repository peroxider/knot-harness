"""Agent instructions: manages additional instruction blocks.

Registered as ``ctx.instructions`` on the Agent plane. Aggregates
CLAUDE.md, project rules, and user-provided instructions.
"""

from __future__ import annotations

from typing import Any


class InstructionsComponent:
    """Agent instruction aggregator with byte budget.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._sections: list[str] = []
        self._max_bytes = 65536

    def add_section(self, text: str) -> None:
        self._sections.append(text)

    def assemble(self) -> str:
        joined = "\n\n".join(self._sections)
        encoded = joined.encode("utf-8")
        if len(encoded) > self._max_bytes:
            encoded = encoded[: self._max_bytes]
            joined = encoded.decode("utf-8", errors="ignore")
        return joined

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._max_bytes = cfg.get("maxBytes", 65536)
        dispose = ctx.parent.register("instructions", self)
        ctx.effect(dispose)
        return dispose


component = InstructionsComponent()