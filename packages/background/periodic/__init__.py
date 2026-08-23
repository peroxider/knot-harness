"""Periodic Daemon: reusable background daemon thread base class.

Provides ``PeriodicDaemon`` — a base class for named daemon threads that
wake up every N seconds and run a hook. Lifecycle is idempotent (calling
``start()`` twice is a no-op), and exceptions in ``_do_tick`` are logged
but do not stop the daemon.

Ported from ``clawcodex_ext/services/periodic/__init__.py``.

Registered as ``ctx.periodic`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)


class PeriodicDaemon:
    """Base class for a named periodic daemon thread.

    Lifecycle:

    * :meth:`start` is **idempotent** — calling it twice is a no-op
      while the daemon is running.
    * :meth:`stop` sets the stop event, joins the thread up to
      ``timeout`` seconds, and clears the thread reference.
    * Subclasses override :meth:`_do_tick` to do per-tick work; the
      default raises ``NotImplementedError``.
    * Exceptions raised by ``_do_tick`` are logged but do not stop
      the daemon — a flaky tick should not take down the cadence.

    The daemon thread is a ``daemon=True`` thread, so a process exit
    will not be blocked by a still-running daemon. Callers that need
    graceful shutdown should still call :meth:`stop` explicitly.
    """

    def __init__(
        self,
        *,
        name: str,
        tick_seconds: float,
        logger_obj: logging.Logger | None = None,
    ) -> None:
        if not isinstance(name, str) or not name:
            raise ValueError("name must be a non-empty string")
        if not isinstance(tick_seconds, (int, float)) or tick_seconds <= 0:
            raise ValueError(f"tick_seconds must be a positive number (got {tick_seconds!r})")
        self._name = name
        self._tick_seconds = float(tick_seconds)
        self._logger = logger_obj or logger
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------

    @property
    def name(self) -> str:
        return self._name

    @property
    def tick_seconds(self) -> float:
        return self._tick_seconds

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> bool:
        """Start the daemon if it is not already running.

        Returns ``True`` if the daemon was started by this call,
        ``False`` if it was already running (idempotent).
        """
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return False
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._loop,
                name=self._name,
                daemon=True,
            )
            self._thread.start()
            return True

    def stop(self, *, timeout: float = 2.0) -> bool:
        """Signal the daemon to exit and join the thread.

        Returns ``True`` if the thread joined within ``timeout`` or if
        no thread was active. Returns ``False`` if the join timed out.
        Safe to call when no daemon is running.
        """
        with self._lock:
            thread = self._thread
        if thread is None:
            return True
        self._stop_event.set()
        thread.join(timeout=timeout)
        joined = not thread.is_alive()
        if not joined:
            self._logger.warning(
                "periodic daemon %r did not stop within %s seconds",
                self._name,
                timeout,
            )
        with self._lock:
            self._thread = None
        return joined

    def __enter__(self) -> "PeriodicDaemon":
        self.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.stop()

    # ------------------------------------------------------------------
    # Subclass hook
    # ------------------------------------------------------------------

    def _do_tick(self) -> None:
        """Override this in a subclass to perform per-tick work."""
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            if self._stop_event.wait(timeout=self._tick_seconds):
                return
            try:
                self._do_tick()
            except Exception:  # noqa: BLE001
                self._logger.exception(
                    "periodic daemon %r tick raised; continuing",
                    self._name,
                )


# ── Cordis Component ──

class PeriodicComponent:
    """Agent-plane periodic daemon base class.

    Provides ``PeriodicDaemon`` for creating background daemon threads
    with idempotent start/stop and per-tick hooks.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "PeriodicDaemon": PeriodicDaemon,
        }
        dispose = ctx.parent.register("periodic", service)
        return dispose


component = PeriodicComponent()