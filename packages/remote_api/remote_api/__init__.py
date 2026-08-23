"""Hermes-compatible Remote Agent API — cordis plugin.

Starts a FastAPI-based remote API server that exposes chat completions
and responses endpoints, backed by the knot-harness agent loop.

Registered as ``ctx.remote_api`` on the Agent plane.

Config keys:
    host: bind address (default "127.0.0.1")
    port: bind port (default 8642)
    provider: LLM provider name override (default None, uses active)
    model: model name override (default None, uses provider default)
    max_turns: max agent turns per request (default 20)
    permission_mode: "bypassPermissions" or "dontAsk" (default "bypassPermissions")
    timeout_seconds: per-request timeout (default 600.0)
    state_limit: max stored responses (default 128)
    api_key: optional bearer token for auth
    enabled: whether to start the server (default True)

inject = ["llm", "tools", "parent"]
"""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class RemoteAPIComponent:
    """Agent-plane remote API server.

    Starts a uvicorn server on ``apply()`` and shuts it down on dispose.

    inject = ["llm", "tools", "parent"]
    """

    inject = ["llm", "tools", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", True):
            return lambda: None

        host = cfg.get("host", "127.0.0.1")
        port = int(cfg.get("port", 8642))
        workspace = Path(cfg.get("workspace", ".")).resolve()
        provider = cfg.get("provider")
        model = cfg.get("model")
        max_turns = int(cfg.get("max_turns", 20))
        permission_mode = cfg.get("permission_mode", "bypassPermissions")
        timeout_seconds = float(cfg.get("timeout_seconds", 600.0))
        state_limit = int(cfg.get("state_limit", 128))
        api_key = cfg.get("api_key")

        from .core import RemoteAPIConfig
        from .server import create_app

        api_config = RemoteAPIConfig(
            workspace=workspace,
            host=host,
            port=port,
            provider=provider,
            model=model,
            max_turns=max_turns,
            permission_mode=permission_mode,  # type: ignore[arg-type]
            timeout_seconds=timeout_seconds,
            state_limit=state_limit,
            api_key=api_key,
        )

        app = create_app(api_config, llm=ctx.llm.active, tools=ctx.tools)

        server_thread: threading.Thread | None = None

        def _run_server() -> None:
            import uvicorn

            uvicorn_config = uvicorn.Config(app, host=host, port=port, log_level="info")
            server = uvicorn.Server(uvicorn_config)

            async def _serve() -> None:
                await server.serve()

            try:
                asyncio.run(_serve())
            except Exception:
                logger.debug("Remote API server stopped", exc_info=True)

        server_thread = threading.Thread(
            target=_run_server, daemon=True, name="remote-api-server"
        )
        server_thread.start()

        logger.info("Remote API server started on %s:%s", host, port)

        dispose = ctx.parent.register("remote_api", {
            "app": app,
            "host": host,
            "port": port,
            "url": f"http://{host}:{port}",
        })
        return dispose


component = RemoteAPIComponent()