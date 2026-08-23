"""Agent capability declaration and discovery.

Provides a capability registry where plugins declare what they can do
and agents discover available capabilities at runtime. Capabilities are
organized by domain and can be filtered, searched, and versioned.

Registered as ``ctx.capabilities`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CapabilityDomain(Enum):
    """Category of a capability."""

    TOOL = "tool"
    PROVIDER = "provider"
    SKILL = "skill"
    COMMAND = "command"
    SERVICE = "service"
    PERMISSION = "permission"
    HOOK = "hook"


@dataclass
class Capability:
    """A declared capability of the agent or one of its plugins.

    Parameters:
        name: Unique identifier within the domain (e.g. "bash", "read_file").
        domain: The category of this capability.
        description: Human-readable explanation of what this capability provides.
        version: Semantic version of the capability.
        parameters: Schema describing the capability's parameters (JSON Schema-like).
        tags: Searchable tags for discovery.
        source: Which plugin or component declared this capability.
    """

    name: str
    domain: CapabilityDomain
    description: str = ""
    version: str = "1.0.0"
    parameters: dict[str, Any] = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    source: str = ""

    def matches(self, query: str) -> bool:
        """Check if this capability matches a search query.

        Searches name, description, tags, and source.
        """
        q = query.lower()
        return (
            q in self.name.lower()
            or q in self.description.lower()
            or any(q in tag.lower() for tag in self.tags)
            or q in self.source.lower()
        )


class CapabilityRegistry:
    """Registry of declared agent capabilities.

    Plugins declare capabilities during activation. Agents and other
    plugins query the registry to discover what's available, check
    for prerequisites, and make routing decisions.
    """

    def __init__(self) -> None:
        self._capabilities: dict[str, dict[str, Capability]] = {}
        for domain in CapabilityDomain:
            self._capabilities[domain.value] = {}

    def declare(
        self,
        name: str,
        domain: CapabilityDomain | str,
        description: str = "",
        version: str = "1.0.0",
        parameters: dict[str, Any] | None = None,
        tags: list[str] | None = None,
        source: str = "",
    ) -> Capability:
        """Declare a new capability.

        If a capability with the same name and domain already exists,
        it is updated with the new information.

        Returns:
            The created or updated Capability.
        """
        if isinstance(domain, str):
            domain = CapabilityDomain(domain)

        cap = Capability(
            name=name,
            domain=domain,
            description=description,
            version=version,
            parameters=parameters or {},
            tags=tags or [],
            source=source,
        )
        self._capabilities[domain.value][name] = cap
        return cap

    def get_capability(self, name: str, domain: CapabilityDomain | str | None = None) -> Capability | None:
        """Get a capability by name, optionally scoped to a domain.

        If domain is None, searches all domains.
        """
        if isinstance(domain, str):
            domain = CapabilityDomain(domain)

        if domain is not None:
            return self._capabilities.get(domain.value, {}).get(name)

        for caps in self._capabilities.values():
            if name in caps:
                return caps[name]
        return None

    def has_capability(self, name: str, domain: CapabilityDomain | str | None = None) -> bool:
        """Check if a capability is registered."""
        return self.get_capability(name, domain) is not None

    def list_capabilities(
        self,
        domain: CapabilityDomain | str | None = None,
        query: str | None = None,
        tags: list[str] | None = None,
    ) -> list[Capability]:
        """List capabilities, optionally filtered by domain, query, or tags.

        Parameters:
            domain: Filter by domain (None = all domains).
            query: Free-text search across name, description, tags, source.
            tags: Filter to capabilities that have ALL of these tags.

        Returns:
            List of matching capabilities.
        """
        if isinstance(domain, str):
            domain = CapabilityDomain(domain)

        domains = (
            [domain.value] if domain is not None
            else list(self._capabilities.keys())
        )

        results: list[Capability] = []
        for d in domains:
            for cap in self._capabilities.get(d, {}).values():
                if query and not cap.matches(query):
                    continue
                if tags and not all(t in cap.tags for t in tags):
                    continue
                results.append(cap)

        results.sort(key=lambda c: (c.domain.value, c.name))
        return results

    def list_domains(self) -> list[str]:
        """List all capability domains with at least one capability."""
        return [d for d, caps in self._capabilities.items() if caps]

    def get_domain_summary(self) -> dict[str, int]:
        """Return a count of capabilities per domain."""
        return {d: len(caps) for d, caps in self._capabilities.items()}

    def remove_capability(self, name: str, domain: CapabilityDomain | str) -> bool:
        """Remove a capability. Returns True if it existed."""
        if isinstance(domain, str):
            domain = CapabilityDomain(domain)
        caps = self._capabilities.get(domain.value, {})
        if name in caps:
            del caps[name]
            return True
        return False

    def clear(self) -> None:
        """Remove all capabilities."""
        for caps in self._capabilities.values():
            caps.clear()


class CapabilitiesComponent:
    """Agent-plane capability declaration and discovery service.

    Provides a registry where plugins declare their capabilities and
    agents query available capabilities at runtime. Supports domain-based
    organization, free-text search, and tag-based filtering.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._registry = CapabilityRegistry()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        service = {
            "declare": self._registry.declare,
            "get_capability": self._registry.get_capability,
            "has_capability": self._registry.has_capability,
            "list_capabilities": self._registry.list_capabilities,
            "list_domains": self._registry.list_domains,
            "get_domain_summary": self._registry.get_domain_summary,
            "remove_capability": self._registry.remove_capability,
            "clear": self._registry.clear,
            "Capability": Capability,
            "CapabilityDomain": CapabilityDomain,
        }
        dispose = ctx.parent.register("capabilities", service)
        return dispose


component = CapabilitiesComponent()