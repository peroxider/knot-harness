"""Host tool registry: the ToolRegistry from python-cordis seams.

Thin wrapper that instantiates the cordis ToolRegistry and registers it
as ``ctx.tools``. Agent-plane components push tool bodies into it.
"""

from __future__ import annotations

from typing import Any

from knot_harness.packages.tools.tools.pipeline import ToolRegistry


class ToolRegistryService:
    """Host-plane tool registry wrapper.

    inject = ["hooks", "parent"]
    """

    inject = ["hooks", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        registry = ToolRegistry(ctx.hooks)
        dispose = ctx.parent.register("tools", registry)
        ctx.effect(dispose)
        return dispose


component = ToolRegistryService()