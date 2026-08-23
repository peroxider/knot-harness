"""Host-plane TUI service: provides a Textual-based interactive REPL.

Registered as ``ctx.tui``. The service provides a ``run_tui`` function
that accepts a pre-built agent and session. The runner plugin calls this
when ``--tui`` is passed, instead of running the plain-text REPL.

inject = ["cmdline_args", "parent"]
"""

from __future__ import annotations

from typing import Any


class TUIService:
    """Provides the TUI app launcher on the host context.

    The inject list is kept minimal so the service registers early.
    The runner passes the pre-built agent and session at call time.

    inject = ["cmdline_args", "parent"]
    """

    inject = ["cmdline_args", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def run_tui(agent: Any, session: Any, *, model: str = "", provider: str = "") -> int:
            """Launch the Textual TUI, blocking until exit.

            Args:
                agent: Pre-built knot-harness Agent instance.
                session: Pre-built knot-harness Session instance.
                model: Model label for the status bar.
                provider: Provider name for the status bar.
            """
            from .app import KnotTUI

            args = ctx.cmdline_args
            app = KnotTUI(
                agent=agent,
                session=session,
                model=model or getattr(agent, "name", "knot"),
                provider=provider,
                workspace_root=args.cwd,
            )
            app.run()
            return 0

        dispose = ctx.parent.register("tui", run_tui)
        ctx.effect(dispose)
        return dispose


component = TUIService()