"""Host session management: live session store + persistence.

Wraps python-cordis SessionStore and persistence providers. Registered as
``ctx.session`` on the Host plane.
"""

from __future__ import annotations

from typing import Any

from knot_harness.packages.session.session.types import Session, SessionStore


class SessionService:
    """Session lifecycle manager with optional persistence.

    inject = ["persistence", "parent"]
    """

    inject = ["persistence", "parent"]

    def __init__(self) -> None:
        self._store = SessionStore()

    @property
    def store(self) -> SessionStore:
        return self._store

    def create(self, session_id: str | None = None) -> Session:
        return self._store.create(session_id)

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._store = SessionStore()

        try:
            persistence = ctx.persistence
        except Exception:
            persistence = None

        if persistence is not None:
            def on_create(sid: str, session: Session | None) -> None:
                if session is not None:
                    persistence.create(sid)
                    session.subscribe(
                        lambda ev, sid=sid, p=persistence: p.append(sid, ev)
                    )

            self._store.subscribe(on_create)

        dispose = ctx.parent.register("session", self)
        ctx.effect(dispose)
        return dispose


component = SessionService()