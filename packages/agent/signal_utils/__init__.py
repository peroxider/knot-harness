"""Tiny pub/sub primitive for pure event signals (no stored state).

Mirrors ``typescript/src/utils/signal.ts``. Distinct from a Store — there is
no ``get_state``, no snapshot. Use this when subscribers only need to know
"something happened" (optionally with event args), not "what is the current
value".

Ported from ``clawcodex_ext/utils/signal.py``.

Registered as ``ctx.signal_utils`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class Signal:
    """Listener-set primitive with ``subscribe``/``emit``/``clear``.

    ``emit`` arguments are untyped (``*args: Any``) — the TS reference uses
    ``ParamSpec`` for typed event args, but Python's ``Protocol[ParamSpec]``
    has historically been flaky on mypy.
    """

    # Ordered set: dict-with-None-values preserves insertion order on
    # CPython 3.7+. Hash+equality-based deduplication, same as ``set``.
    _listeners: dict[Callable[..., None], None] = field(default_factory=dict)

    def subscribe(self, listener: Callable[..., None]) -> Callable[[], None]:
        """Register ``listener``. Returns an idempotent unsubscribe function."""
        self._listeners[listener] = None

        def unsubscribe() -> None:
            self._listeners.pop(listener, None)

        return unsubscribe

    def emit(self, *args: Any, **kwargs: Any) -> None:
        """Call every subscribed listener with the given args.

        Iterates a snapshot taken at emit-entry; mid-iteration
        subscribe/unsubscribe does not affect the current emit. Exceptions
        raised by listeners propagate to the caller.
        """
        for listener in list(self._listeners):
            listener(*args, **kwargs)

    def clear(self) -> None:
        """Remove all listeners. Useful in dispose/reset paths."""
        self._listeners.clear()


def create_signal() -> Signal:
    """Factory matching the TS ``createSignal<Args>()`` name. Returns a
    fresh ``Signal`` with no listeners."""
    return Signal()


class SignalUtilsComponent:
    """Agent-plane signal utility service.

    Provides ``Signal`` and ``create_signal`` for pub/sub event patterns.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "Signal": Signal,
            "create_signal": create_signal,
        }
        dispose = ctx.parent.register("signal_utils", service)
        return dispose


component = SignalUtilsComponent()