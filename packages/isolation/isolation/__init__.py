"""Isolation domain system for cordis service scoping.

Provides scope tracking for the dual-plane architecture (Host vs Agent),
preventing service leaks between isolation boundaries.

A ``ScopeKey`` forms a tree mirroring ``ctx.extend()`` / ``ctx.isolate()``
calls. Each scope tracks which services were registered within it, enabling
detection of leaks across scope boundaries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ScopeKey:
    """A node in the isolation scope tree.

    Each ``ctx.extend()`` or ``ctx.isolate()`` call produces a new ScopeKey
    child. The root scope represents the host plane.
    """

    id: str
    parent: ScopeKey | None = None

    def chain(self) -> list[ScopeKey]:
        """Return the scope chain from root to this node."""
        result: list[ScopeKey] = []
        current: ScopeKey | None = self
        while current is not None:
            result.append(current)
            current = current.parent
        result.reverse()
        return result

    def __repr__(self) -> str:
        chain = " → ".join(s.id for s in self.chain())
        return f"ScopeKey({chain})"


class ScopeManager:
    """Manages isolation scope creation and tracking.

    Usage::

        manager = ScopeManager()
        host_scope = manager.create_scope("host")
        agent_scope = manager.create_scope("agent", parent=host_scope)
        ctx.register("scope", agent_scope)
    """

    def __init__(self) -> None:
        self._scopes: dict[str, ScopeKey] = {}

    def create_scope(self, id: str, parent: ScopeKey | None = None) -> ScopeKey:
        """Create a new scope key, optionally as a child of ``parent``."""
        scope = ScopeKey(id=id, parent=parent)
        self._scopes[id] = scope
        return scope

    def scope_of(self, ctx: Any) -> ScopeKey | None:
        """Retrieve the ScopeKey registered on a cordis context."""
        try:
            return ctx.get("scope")
        except (KeyError, AttributeError):
            return None

    def within_scope(self, service_name: str, scope: ScopeKey, ctx: Any) -> bool:
        """Check whether a service was registered within the given scope.

        Walks up the scope chain to find where the service was registered.
        """
        try:
            svc = ctx.get(service_name)
        except (KeyError, AttributeError):
            return False

        svc_scope = getattr(svc, "_scope", None)
        if svc_scope is None:
            return False

        # Walk up the service's scope chain, looking for the query scope
        current: ScopeKey | None = svc_scope
        while current is not None:
            if current is scope:
                return True
            current = current.parent
        return False


class IsolateRealm:
    """A service registry scoped to an isolation boundary.

    Wraps a portion of a cordis context, tracking which scope each
    registered service belongs to. Used to detect leaks when a service
    from one scope is accessed from another.

    Usage::

        realm = IsolateRealm(agent_scope)
        dispose = realm.register("my-service", impl, ctx)
    """

    def __init__(self, scope: ScopeKey) -> None:
        self._scope = scope
        self._services: dict[str, Any] = {}

    @property
    def scope(self) -> ScopeKey:
        return self._scope

    def register(self, name: str, impl: Any, ctx: Any) -> Any:
        """Register a service on the cordis context and track its scope.

        Attaches ``_scope`` to the implementation so ``ScopeManager.within_scope``
        can trace it back to this realm.
        """
        impl._scope = self._scope
        self._services[name] = impl
        return ctx.register(name, impl)

    def get(self, name: str) -> Any | None:
        """Get a service registered in this realm."""
        return self._services.get(name)

    def list_services(self) -> list[str]:
        """List all service names registered in this realm."""
        return list(self._services.keys())


def detect_leaked_services(host_ctx: Any, agent_ctx: Any) -> list[str]:
    """Detect services that leaked from the agent plane to the host plane.

    Compares service identities between the two contexts. A service is
    considered "leaked" if the same object instance appears in both
    the host and agent service registries.

    Returns a list of leaked service names.
    """
    leaked: list[str] = []

    host_services = getattr(host_ctx, "_services", {})
    agent_services = getattr(agent_ctx, "_services", {})

    for name in agent_services:
        if name in host_services:
            if agent_services[name] is host_services[name]:
                leaked.append(name)

    return leaked