"""Provider CLI command dispatcher — cordis plugin.

Registers slash-command handlers for provider management:
list, show, current, use, unset.

Registered as ``ctx.provider_cmd``.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class ProviderCmdComponent:
    """Agent-plane component for provider CLI commands.

    Registers subcommand handlers for managing LLM providers at runtime.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        subcommands = {
            "list": lambda: "list providers",
            "show": lambda name: f"show provider {name}",
            "current": lambda: "show current provider",
            "use": lambda name: f"use provider {name}",
            "unset": lambda: "unset current provider",
        }

        dispose = ctx.parent.register("provider_cmd", {
            "available": True,
            "subcommands": subcommands,
            "commands": list(subcommands.keys()),
        })
        return dispose


component = ProviderCmdComponent()
