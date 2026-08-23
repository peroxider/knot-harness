"""CCR Remote Session client — cordis plugin.

Provides a WebSocket-based client for connecting to claude.ai CCR sessions
(``/v1/sessions/ws/{id}/subscribe``). This is the *client* side of remote
sessions — it connects TO claude.ai, as opposed to ``remote_api`` which
exposes knot-harness AS a server.

Requires the ``websockets`` library (optional). When unavailable, the plugin
logs a warning and registers a no-op stub.

Registered as ``ctx.remote`` on the Agent plane.

Config keys:
    enabled: whether to activate (default True)
    base_url: WebSocket base URL (default "wss://api.anthropic.com")

inject = ["parent"]
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class RemoteComponent:
    """Agent-plane CCR remote session client.

    Provides ``RemoteSessionManager`` and ``SessionsWebSocket`` factories
    for connecting to claude.ai CCR sessions.

    inject = ["parent"]
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", True):
            return lambda: None

        base_url = cfg.get("base_url", "wss://api.anthropic.com")

        # Check optional dependency
        try:
            import websockets  # noqa: F401
        except ImportError:
            logger.warning(
                "Remote CCR client disabled: websockets not installed. "
                "Install with: pip install websockets"
            )
            dispose = ctx.parent.register("remote", {
                "available": False,
                "reason": "websockets not installed",
                "RemoteSessionManager": None,
                "SessionsWebSocket": None,
                "base_url": base_url,
            })
            ctx.effect(dispose)
            return dispose

        from .remote_session_manager import (
            RemoteSessionConfig,
            RemoteSessionCallbacks,
            RemoteSessionManager,
            create_remote_session_config,
        )
        from .sessions_websocket import SessionsWebSocket

        dispose = ctx.parent.register("remote", {
            "available": True,
            "base_url": base_url,
            "RemoteSessionManager": RemoteSessionManager,
            "SessionsWebSocket": SessionsWebSocket,
            "RemoteSessionConfig": RemoteSessionConfig,
            "RemoteSessionCallbacks": RemoteSessionCallbacks,
            "create_remote_session_config": create_remote_session_config,
        })
        ctx.effect(dispose)
        logger.info("Remote CCR client registered (base_url=%s)", base_url)
        return dispose


component = RemoteComponent()