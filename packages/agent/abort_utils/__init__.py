"""Abort controller primitive — mirrors the Web API ``AbortController`` pattern.

Ported from ``clawcodex_ext/utils/abort_controller.py``.

Provides ``AbortController`` / ``AbortSignal`` for cooperative cancellation
in async agent code. Supports parent-child chains where a child aborts when
its parent does (one-way propagation — child abort does NOT propagate up).

Registered as ``ctx.abort_utils`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable


class AbortError(Exception):
    """Raised by ``throw_if_aborted()`` when the signal has been aborted."""

    def __init__(self, reason: str = "aborted"):
        super().__init__(reason)
        self.reason = reason


@dataclass
class AbortSignal:
    """Signal that fires listeners when an ``AbortController`` aborts.

    Mirrors the Web API ``AbortSignal``. Listeners are called in insertion
    order; exceptions are caught and suppressed (matching TS behaviour).
    """

    _aborted: bool = False
    _reason: str | None = None
    _listeners: list[Callable[[], None]] = field(default_factory=list)

    @property
    def aborted(self) -> bool:
        return self._aborted

    @property
    def reason(self) -> str | None:
        return self._reason

    def add_listener(
        self,
        callback: Callable[[], None],
        *,
        once: bool = False,
    ) -> Callable[[], None]:
        """Register an abort listener.

        Returns the *registered* callback so callers can pass it to
        ``remove_listener`` later. When ``once=True`` the wrapper removes
        itself after firing.
        """
        if once:

            def wrapper() -> None:
                self.remove_listener(wrapper)
                callback()

            self._listeners.append(wrapper)
            return wrapper
        self._listeners.append(callback)
        return callback

    def remove_listener(self, callback: Callable[[], None]) -> None:
        try:
            self._listeners.remove(callback)
        except ValueError:
            pass

    def _fire(self, reason: str | None) -> None:
        self._aborted = True
        self._reason = reason
        for listener in list(self._listeners):
            try:
                listener()
            except Exception:
                pass

    def throw_if_aborted(self) -> None:
        if self._aborted:
            raise AbortError(self._reason or "aborted")


class AbortController:
    """Controller that can abort an associated ``AbortSignal``.

    Mirrors the Web API ``AbortController``.
    """

    def __init__(self) -> None:
        self.signal = AbortSignal()

    def abort(self, reason: str | None = "aborted") -> None:
        if not self.signal.aborted:
            self.signal._fire(reason)


def create_abort_controller() -> AbortController:
    """Factory for a fresh ``AbortController``."""
    return AbortController()


def create_child_abort_controller(parent: AbortController) -> AbortController:
    """Create a child controller that aborts when its parent does.

    Aborting the child does NOT propagate up to the parent — one-way
    semantic. The parent listener is registered ``once=True`` so a single
    fire detaches it.
    """
    child = AbortController()

    if parent.signal.aborted:
        child.abort(parent.signal.reason)
        return child

    def _on_parent_abort() -> None:
        child.abort(parent.signal.reason)

    registered = parent.signal.add_listener(_on_parent_abort, once=True)

    def _detach_parent_listener() -> None:
        parent.signal.remove_listener(registered)

    child.signal.add_listener(_detach_parent_listener, once=True)
    return child


class AbortUtilsComponent:
    """Agent-plane abort controller service.

    Provides ``AbortController``, ``AbortSignal``, ``AbortError``, and
    factory functions for cooperative async cancellation.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "AbortController": AbortController,
            "AbortSignal": AbortSignal,
            "AbortError": AbortError,
            "create_abort_controller": create_abort_controller,
            "create_child_abort_controller": create_child_abort_controller,
        }
        dispose = ctx.parent.register("abort_utils", service)
        return dispose


component = AbortUtilsComponent()