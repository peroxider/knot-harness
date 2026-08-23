"""Boot-plane cmdline service: provides launcher-fact services on the context.

Following dsh's cmdline pattern, the launcher (main.py) parses only its own
flags and registers the result as ``ctx.cmdline_args`` before any config-tree
entry mounts. This component provides ``ctx.app_exit`` for bounded process
shutdown. Any plugin may inject ``cmdline_args`` to read the invocation's
arguments.
"""

from __future__ import annotations

import sys
from typing import Any


class CmdlineService:
    """Provides app_exit on the host context.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def app_exit(code: int = 0) -> None:
            sys.exit(code)

        dispose = ctx.parent.register("app_exit", app_exit)
        ctx.effect(dispose)
        return lambda: None


component = CmdlineService()