"""Host LLM registry: manages available LLM adapter instances.

Registered as ``ctx.llm`` on the Host plane. Providers register their
adapters here; the agent loop resolves the active one at runtime.
"""

from __future__ import annotations

from typing import Any

from knot_harness.packages.llm.llm.adapter import LlmAdapter


class LlmRegistry:
    """Registry of LLM provider adapters.

    inject = ["parent"]  -- no dependencies; providers push into this
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._adapters: dict[str, LlmAdapter] = {}
        self._active: str | None = None

    def register(self, name: str, adapter: LlmAdapter) -> Any:
        self._adapters[name] = adapter
        if self._active is None:
            self._active = name

        def dispose() -> None:
            self._adapters.pop(name, None)
            if self._active == name:
                self._active = next(iter(self._adapters), None)

        return dispose

    def set_active(self, name: str) -> None:
        if name not in self._adapters:
            raise KeyError(f"no adapter registered for {name!r}")
        self._active = name

    @property
    def active(self) -> LlmAdapter:
        if self._active is None:
            raise RuntimeError("no LLM adapter registered")
        return self._adapters[self._active]

    def get(self, name: str) -> LlmAdapter:
        return self._adapters[name]

    def list(self) -> list[str]:
        return sorted(self._adapters)

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("llm", self)
        ctx.effect(dispose)
        return dispose


component = LlmRegistry()