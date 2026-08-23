"""WebSocket client for ``/v1/sessions/ws/{id}/subscribe`` (claude.ai → CCR).

Adapted from clawcodex ``clawcodex_ext/remote/sessions_websocket.py``.
Uses vendored ``_types`` for close codes instead of ``src.bridge.*``.

Reconnection strategy is discriminated by close code:

  - **4003 (unauthorized)**: stop immediately. Permanent rejection.
  - **4001 (session not found)**: max 3 retries with linear backoff
    (transient during compaction).
  - **other transient**: max 5 attempts with constant-delay retry
    (``RECONNECT_DELAY_SECONDS = 2.0``).

``websockets`` is an optional dependency — the plugin logs a warning and
registers a no-op stub when it is unavailable.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid as _uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Literal

from ._types import (
    WS_CLOSE_PERMANENT_UNAUTHORIZED,
    WS_CLOSE_SESSION_NOT_FOUND,
)

logger = logging.getLogger(__name__)

#: Tristate WS lifecycle.
ConnectionState = Literal["closed", "connecting", "connected"]

#: Constant retry delay (matching TS SessionsWebSocket.ts:17).
RECONNECT_DELAY_SECONDS = 2.0

#: Max retries for the generic-transient path.
MAX_RECONNECT_ATTEMPTS = 5

#: Max retries for the 4001 session-not-found path.
MAX_SESSION_NOT_FOUND_RETRIES = 3

#: Application-level ping interval.
PING_INTERVAL_SECONDS = 30.0


GetAccessToken = Callable[[], str]


@dataclass
class SessionsWebSocketCallbacks:
    """Per-session event callbacks. All may be sync or async."""

    on_message: Callable[[dict], None | Awaitable[None]]
    on_close: Callable[[], None | Awaitable[None]] | None = None
    on_error: Callable[[Exception], None | Awaitable[None]] | None = None
    on_connected: Callable[[], None | Awaitable[None]] | None = None
    on_reconnecting: Callable[[], None | Awaitable[None]] | None = None


def _is_sessions_message(value: object) -> bool:
    """Permissive type guard: any dict with a string ``type`` field."""
    return isinstance(value, dict) and isinstance(value.get("type"), str)


def _get_websockets() -> Any:
    """Return the websockets module or None if unavailable."""
    try:
        import websockets
        return websockets
    except ImportError:
        return None


class SessionsWebSocket:
    """WS client for the claude.ai → CCR session-subscribe stream.

    Lifecycle:
        ws = SessionsWebSocket(session_id, org_uuid, get_token, callbacks)
        await ws.connect()
        await ws.send_control_response(resp)
        await ws.send_control_request(inner)
        ws.is_connected()
        await ws.disconnect()
        await ws.reconnect()
    """

    def __init__(
        self,
        session_id: str,
        org_uuid: str,
        get_access_token: GetAccessToken,
        callbacks: SessionsWebSocketCallbacks,
        *,
        base_url: str = "wss://api.anthropic.com",
        anthropic_version: str = "2023-06-01",
    ) -> None:
        self._session_id = session_id
        self._org_uuid = org_uuid
        self._get_access_token = get_access_token
        self._callbacks = callbacks
        self._base_url = base_url.rstrip("/")
        self._anthropic_version = anthropic_version

        self._ws: Any = None
        self._reader_task: asyncio.Task[None] | None = None
        self._reconnect_task: asyncio.Task[None] | None = None
        self._state: ConnectionState = "closed"
        self._user_disconnected = False
        self._reconnect_attempts = 0
        self._not_found_retries = 0

    # ─── State queries ────────────────────────────────────────────────

    def is_connected(self) -> bool:
        return self._state == "connected"

    @property
    def state(self) -> ConnectionState:
        return self._state

    # ─── Lifecycle ────────────────────────────────────────────────────

    async def connect(self) -> None:
        if self._state in ("connecting", "connected"):
            logger.debug(
                "[SessionsWebSocket] connect() called in state=%s; ignoring",
                self._state,
            )
            return
        if self._user_disconnected:
            logger.debug("[SessionsWebSocket] connect() called after disconnect(); ignoring")
            return

        websockets_mod = _get_websockets()
        if websockets_mod is None:
            logger.error("[SessionsWebSocket] websockets not installed; cannot connect")
            return

        self._state = "connecting"
        url = (
            f"{self._base_url}/v1/sessions/ws/{self._session_id}/subscribe"
            f"?organization_uuid={self._org_uuid}"
        )
        headers = {
            "Authorization": f"Bearer {self._get_access_token()}",
            "anthropic-version": self._anthropic_version,
        }
        try:
            ws = await websockets_mod.asyncio.client.connect(
                url,
                additional_headers=headers,
                ping_interval=PING_INTERVAL_SECONDS,
            )
        except (websockets_mod.exceptions.WebSocketException, OSError) as exc:
            self._state = "closed"
            await self._invoke(self._callbacks.on_error, exc)
            self._schedule_reconnect_or_close()
            return

        if self._state != "connecting":
            logger.debug(
                "[SessionsWebSocket] disconnect() ran during handshake (state=%s); "
                "closing orphan WS",
                self._state,
            )
            try:
                await ws.close()
            except (websockets_mod.exceptions.ConnectionClosed, OSError):
                pass
            return

        self._ws = ws
        self._state = "connected"
        self._reconnect_attempts = 0
        self._not_found_retries = 0
        await self._invoke(self._callbacks.on_connected)
        self._reader_task = asyncio.get_running_loop().create_task(
            self._read_loop(),
            name="sessions-ws-reader",
        )

    async def disconnect(self) -> None:
        was_quiescent = (
            self._state == "closed"
            and self._user_disconnected
            and self._ws is None
            and (self._reader_task is None or self._reader_task.done())
        )
        self._state = "closed"
        self._user_disconnected = True
        if self._reconnect_task is not None and not self._reconnect_task.done():
            self._reconnect_task.cancel()
        if was_quiescent:
            return
        ws, self._ws = self._ws, None
        if self._reader_task is not None and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
        if ws is not None:
            try:
                await ws.close()
            except (OSError, Exception):
                pass

    async def reconnect(self) -> None:
        self._reconnect_attempts = 0
        self._not_found_retries = 0
        self._user_disconnected = False
        self._state = "closed"
        ws, self._ws = self._ws, None
        if ws is not None:
            try:
                await ws.close()
            except (OSError, Exception):
                pass
        if self._reader_task is not None and not self._reader_task.done():
            self._reader_task.cancel()
            try:
                await self._reader_task
            except (asyncio.CancelledError, Exception):
                pass
        await asyncio.sleep(0.5)
        await self.connect()

    # ─── Send API ─────────────────────────────────────────────────────

    async def send_control_response(self, response: dict) -> None:
        if self._state != "connected" or self._ws is None:
            logger.warning("[SessionsWebSocket] cannot send: state=%s", self._state)
            return
        try:
            await self._ws.send(json.dumps(response))
        except (OSError, Exception) as exc:
            logger.warning("[SessionsWebSocket] send failed: %s", exc)

    async def send_control_request(self, inner: dict) -> None:
        if self._state != "connected" or self._ws is None:
            logger.warning("[SessionsWebSocket] cannot send: state=%s", self._state)
            return
        envelope = {
            "type": "control_request",
            "request_id": str(_uuid.uuid4()),
            "request": inner,
        }
        try:
            await self._ws.send(json.dumps(envelope))
        except (OSError, Exception) as exc:
            logger.warning("[SessionsWebSocket] send failed: %s", exc)

    # ─── Read loop ────────────────────────────────────────────────────

    async def _read_loop(self) -> None:
        ws = self._ws
        assert ws is not None
        websockets_mod = _get_websockets()
        try:
            async for raw in ws:
                text = raw if isinstance(raw, str) else raw.decode("utf-8", errors="replace")
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError as exc:
                    logger.debug("[SessionsWebSocket] parse error: %s", exc)
                    continue
                if not _is_sessions_message(parsed):
                    logger.debug("[SessionsWebSocket] ignoring non-message: %s", parsed)
                    continue
                await self._invoke(self._callbacks.on_message, parsed)
        except Exception as exc:
            if websockets_mod is not None:
                if isinstance(exc, websockets_mod.exceptions.ConnectionClosed):
                    close_code = exc.rcvd.code if exc.rcvd else None
                    self._on_ws_close(close_code)
                    return
            await self._invoke(self._callbacks.on_error, exc)
            self._on_ws_close(None)

    def _on_ws_close(self, close_code: int | None) -> None:
        if self._state == "closed":
            return
        self._state = "closed"
        self._ws = None

        if self._user_disconnected:
            logger.debug("[SessionsWebSocket] _on_ws_close after disconnect(); no reconnect")
            return

        if close_code == WS_CLOSE_PERMANENT_UNAUTHORIZED:
            logger.debug("[SessionsWebSocket] permanent close 4003; not reconnecting")
            asyncio.get_running_loop().create_task(self._invoke(self._callbacks.on_close))
            return

        if close_code == WS_CLOSE_SESSION_NOT_FOUND:
            self._not_found_retries += 1
            if self._not_found_retries > MAX_SESSION_NOT_FOUND_RETRIES:
                logger.debug("[SessionsWebSocket] 4001 retry budget exhausted; not reconnecting")
                asyncio.get_running_loop().create_task(self._invoke(self._callbacks.on_close))
                return
            delay = RECONNECT_DELAY_SECONDS * self._not_found_retries
            self._schedule_reconnect_with_delay(delay)
            return

        self._reconnect_attempts += 1
        if self._reconnect_attempts > MAX_RECONNECT_ATTEMPTS:
            logger.debug("[SessionsWebSocket] not reconnecting (budget exhausted)")
            asyncio.get_running_loop().create_task(self._invoke(self._callbacks.on_close))
            return
        self._schedule_reconnect_with_delay(RECONNECT_DELAY_SECONDS)

    def _schedule_reconnect_or_close(self) -> None:
        if self._user_disconnected:
            return
        if self._state != "closed":
            return
        self._reconnect_attempts += 1
        if self._reconnect_attempts > MAX_RECONNECT_ATTEMPTS:
            asyncio.get_running_loop().create_task(self._invoke(self._callbacks.on_close))
            return
        self._schedule_reconnect_with_delay(RECONNECT_DELAY_SECONDS)

    def _schedule_reconnect_with_delay(self, delay_seconds: float) -> None:
        async def _do_reconnect() -> None:
            await self._invoke(self._callbacks.on_reconnecting)
            try:
                await asyncio.sleep(delay_seconds)
            except asyncio.CancelledError:
                return
            if self._user_disconnected or self._state != "closed":
                return
            await self.connect()

        loop = asyncio.get_running_loop()
        self._reconnect_task = loop.create_task(_do_reconnect(), name="sessions-ws-reconnect")

    # ─── Internal: callback helper ───────────────────────────────────

    @staticmethod
    async def _invoke(callback: Callable[..., object] | None, /, *args: object) -> None:
        if callback is None:
            return
        result = callback(*args)
        if asyncio.iscoroutine(result):
            await result


__all__ = [
    "ConnectionState",
    "GetAccessToken",
    "MAX_RECONNECT_ATTEMPTS",
    "MAX_SESSION_NOT_FOUND_RETRIES",
    "PING_INTERVAL_SECONDS",
    "RECONNECT_DELAY_SECONDS",
    "SessionsWebSocket",
    "SessionsWebSocketCallbacks",
]