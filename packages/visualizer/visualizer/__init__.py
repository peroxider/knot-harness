"""Visualizer cordis plugin — session visualization web dashboard.

Provides a FastAPI-based web application for visualizing agent execution
sessions via Gantt charts, timelines, and performance analytics.

Ported from ``clawcodex/extensions/visualizer/``.

Registered as ``ctx.visualizer`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class VisualizerComponent:
    """Agent-plane visualizer web dashboard.

    Starts a uvicorn server on ``apply()`` and shuts it down on dispose.

    Config keys:
        host: bind address (default "0.0.0.0")
        port: bind port (default 8765)
        sessions_dir: path to session directories (default ~/.knot-harness/sessions)
        transcripts_dir: path to transcript files (default ~/.knot-harness/transcripts)
        workspaces_file: path to workspaces.json (default ~/.knot-harness/workspaces.json)
        reports_dir: path to orchestrator reports (default ~/.knot-harness/reports)
        allow_import: enable session import API (default False)
        enabled: whether to start the server (default True)

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if not cfg.get("enabled", True):
            return lambda: None

        host = cfg.get("host", "0.0.0.0")
        port = int(cfg.get("port", 8765))
        sessions_dir = _resolve_path(cfg.get("sessions_dir"))
        transcripts_dir = _resolve_path(cfg.get("transcripts_dir"))
        workspaces_file = _resolve_path(cfg.get("workspaces_file"))
        reports_dir = _resolve_path(cfg.get("reports_dir"))
        allow_import = bool(cfg.get("allow_import", False))

        from .server import create_app

        app = create_app(
            sessions_dir=sessions_dir,
            transcripts_dir=transcripts_dir,
            workspaces_file=workspaces_file,
            reports_dir=reports_dir,
            allow_import=allow_import,
            host=host,
            port=port,
        )

        server_thread: threading.Thread | None = None

        def _run_server() -> None:
            import uvicorn

            config = uvicorn.Config(app, host=host, port=port, log_level="info")
            server = uvicorn.Server(config)

            async def _serve() -> None:
                await server.serve()

            try:
                asyncio.run(_serve())
            except Exception:
                logger.debug("Visualizer server stopped", exc_info=True)

        server_thread = threading.Thread(target=_run_server, daemon=True, name="viz-server")
        server_thread.start()

        logger.info("Visualizer server started on %s:%s", host, port)

        def dispose() -> None:
            logger.info("Visualizer server disposed")

        dispose = ctx.parent.register("visualizer", {
            "app": app,
            "host": host,
            "port": port,
            "url": f"http://{host}:{port}" if host == "0.0.0.0" else f"http://localhost:{port}",
        })
        return dispose


def _resolve_path(value: Any) -> Path | None:
    if value is None:
        return None
    if isinstance(value, Path):
        return value
    return Path(str(value))


component = VisualizerComponent()