"""Feature gate: runtime feature toggle system with dependency checking.

Provides a ``FeatureRegistry`` that stores ``FeatureFlag`` declarations and
resolves their effective state through a priority chain: programmatic override
→ environment variable → persisted config → registered default.

Ported from ``clawcodex_ext/feature_gate/`` (types, registry, config).

Registered as ``ctx.feature_gate`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_ENV_PREFIX = "KNOT_FEATURE_"


@dataclass
class FeatureFlag:
    """Declaration of a single runtime feature flag.

    Parameters:
        name: Unique identifier for the feature flag.
        default: Whether the feature is enabled by default.
        deps: Names of other features that must be enabled for this
            feature to function correctly.
        mutex_with: Names of features that are mutually exclusive
            with this one (cannot be enabled simultaneously).
        description: Human-readable explanation of what the feature does.
    """

    name: str
    default: bool = False
    deps: list[str] = field(default_factory=list)
    mutex_with: list[str] = field(default_factory=list)
    description: str = ""

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("FeatureFlag name must be a non-empty string")
        object.__setattr__(self, "deps", list(dict.fromkeys(self.deps)))
        object.__setattr__(self, "mutex_with", list(dict.fromkeys(self.mutex_with)))


class FeatureRegistry:
    """Central store for runtime feature flags.

    Resolution order (highest → lowest priority):

    1. Programmatic overrides set via ``set_override``.
    2. Environment variables ``KNOT_FEATURE_<NAME>``.
    3. Persisted config file (``features.json``).
    4. The ``default`` value on the registered ``FeatureFlag``.

    Unknown (unregistered) feature names always resolve to *disabled*.
    """

    def __init__(self, config_file: Path | None = None) -> None:
        self._features: dict[str, FeatureFlag] = {}
        self._overrides: dict[str, bool] = {}
        self._config_file: Path | None = config_file
        self._config_cache: dict[str, bool] = {}
        self._config_loaded = False

    # -- Registration --

    def register(self, flag: FeatureFlag) -> None:
        """Register a feature flag. Raises ValueError on duplicate."""
        if flag.name in self._features:
            raise ValueError(f"Duplicate feature flag: {flag.name}")
        self._features[flag.name] = flag

    def register_many(self, flags: list[FeatureFlag]) -> None:
        """Register multiple flags at once."""
        for flag in flags:
            self.register(flag)

    def unregister(self, name: str) -> None:
        """Remove a feature flag. No-op if unknown."""
        self._features.pop(name, None)

    # -- Overrides --

    def set_override(self, name: str, enabled: bool) -> None:
        """Programmatically override a feature's state (highest priority)."""
        self._overrides[name] = enabled

    def clear_override(self, name: str) -> None:
        """Remove a programmatic override."""
        self._overrides.pop(name, None)

    def clear_all_overrides(self) -> None:
        """Remove all programmatic overrides."""
        self._overrides.clear()

    # -- Resolution --

    def is_enabled(self, name: str) -> bool:
        """Return the effective enabled state for *name*.

        Resolution order: override > env var > config file > default.
        Unregistered names return ``False``.
        """
        if name in self._overrides:
            return self._overrides[name]

        env_val = os.environ.get(f"{_ENV_PREFIX}{name}")
        if env_val is not None:
            return env_val.lower() in ("1", "true", "yes")

        self._ensure_config_loaded()
        if name in self._config_cache:
            return self._config_cache[name]

        flag = self._features.get(name)
        return flag.default if flag else False

    def get_state(self, name: str) -> bool | None:
        """Return the effective state, or None if unregistered."""
        if name not in self._features:
            return None
        return self.is_enabled(name)

    def list_features(self) -> list[str]:
        """Return all registered feature names."""
        return list(self._features.keys())

    def get_flag(self, name: str) -> FeatureFlag | None:
        """Return the raw FeatureFlag declaration, or None."""
        return self._features.get(name)

    # -- Dependency & mutual-exclusion --

    def check_deps(self, name: str) -> list[str]:
        """Return dependency names that are NOT enabled."""
        flag = self._features.get(name)
        if not flag or not flag.deps:
            return []
        return [dep for dep in flag.deps if not self.is_enabled(dep)]

    def check_mutex(self, name: str) -> list[str]:
        """Return conflicting feature names that ARE enabled."""
        flag = self._features.get(name)
        if not flag or not flag.mutex_with:
            return []
        return [m for m in flag.mutex_with if self.is_enabled(m)]

    def validate(self, name: str) -> tuple[bool, list[str]]:
        """Validate that a feature can be safely enabled.

        Returns:
            ``(ok, errors)`` — ok is True when there are no unresolved
            dependencies or mutex conflicts.
        """
        errors: list[str] = []
        missing = self.check_deps(name)
        if missing:
            errors.append(f"Missing dependencies: {missing}")
        conflicts = self.check_mutex(name)
        if conflicts:
            errors.append(f"Mutex conflicts: {conflicts}")
        return (len(errors) == 0, errors)

    # -- Bulk --

    def get_effective_states(self) -> dict[str, bool]:
        """Return a snapshot of all registered feature states."""
        return {name: self.is_enabled(name) for name in self._features}

    # -- Persistence --

    def save_config(self) -> None:
        """Persist the current effective states to the config file."""
        if not self._config_file:
            return
        try:
            self._config_file.parent.mkdir(parents=True, exist_ok=True)
            states = self.get_effective_states()
            with open(self._config_file, "w", encoding="utf-8") as fh:
                json.dump(states, fh, indent=2, sort_keys=True)
            self._config_cache.update(states)
            self._config_loaded = True
        except OSError as exc:
            logger.warning("Failed to save feature config: %s", exc)

    def reload_config(self) -> None:
        """Force-reload the config file from disk."""
        self._config_loaded = False
        self._config_cache.clear()

    def _ensure_config_loaded(self) -> None:
        if self._config_loaded or not self._config_file:
            return
        try:
            if self._config_file.exists():
                data = json.loads(self._config_file.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self._config_cache = {k: bool(v) for k, v in data.items()}
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to load feature config: %s", exc)
        self._config_loaded = True


# -- Default feature flags (mirror clawcodex defaults) --

_DEFAULT_FLAGS: list[FeatureFlag] = [
    FeatureFlag(
        name="AGENTIC_MODE",
        default=False,
        description="Enable agentic multi-step planning mode",
    ),
    FeatureFlag(
        name="ORCHESTRATOR_LOOP",
        default=False,
        description="Enable the orchestrator autonomous loop",
    ),
    FeatureFlag(
        name="DAEMON",
        default=False,
        description="Enable the background daemon process",
    ),
    FeatureFlag(
        name="BRIDGE_MODE",
        default=False,
        description="Enable multi-session bridge mode",
    ),
]


class FeatureGateComponent:
    """Agent-plane feature gate service.

    Provides a ``FeatureRegistry`` instance for runtime feature toggles
    with dependency checking and multi-tier resolution.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        config_file = cfg.get("configFile")
        config_path = Path(config_file) if config_file else None

        registry = FeatureRegistry(config_file=config_path)
        registry.register_many(_DEFAULT_FLAGS)

        # Allow config to pre-register additional flags
        for entry in cfg.get("flags", []):
            if isinstance(entry, dict):
                registry.register(FeatureFlag(**entry))

        dispose = ctx.parent.register("feature_gate", registry)
        return dispose


component = FeatureGateComponent()