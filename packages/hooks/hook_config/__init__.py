"""Hook configuration: YAML/JSON hook definition loading and validation.

Provides declarative hook configuration — load hook definitions from YAML
or JSON files, validate them against the active hook registry, and register
configured hooks. Supports conditional enabling, priority ordering, and
config-driven hook assembly.

Registered as ``ctx.hook_config`` on the Host plane.

inject = ["hooks", "parent"]
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class HookConfig:
    """A single hook configuration entry.

    Parameters:
        name: Unique identifier for this hook configuration.
        event: The hook event name to subscribe to (e.g. "tools_pre_execute").
        handler_module: Dotted Python path to the handler callable.
        priority: Execution priority (lower = earlier, like pluggy hookimpls).
        enabled: Whether this hook is active.
        config: Arbitrary configuration passed to the handler.
    """

    name: str
    event: str
    handler_module: str = ""
    priority: int = 0
    enabled: bool = True
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class HookValidationResult:
    """Result of validating a hook configuration."""

    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


KNOWN_HOOK_EVENTS = frozenset({
    # Lifecycle
    "agent_start",
    "agent_stop",
    "session_start",
    "session_end",
    "turn_start",
    "turn_end",
    # Tool execution
    "tools_pre_execute",
    "tools_post_execute",
    "tool_error",
    # Permissions
    "permission_check",
    "permission_denied",
    # Context
    "context_compact",
    "context_collapse",
    # LLM
    "llm_pre_request",
    "llm_post_response",
    "llm_error",
    # Subagent
    "subagent_spawn",
    "subagent_complete",
    "subagent_error",
    # Compaction
    "compaction_start",
    "compaction_end",
    # Commands
    "command_pre_execute",
    "command_post_execute",
    # Skills
    "skill_loaded",
    "skill_executed",
    # Goal
    "goal_created",
    "goal_completed",
    "goal_failed",
    # Memory
    "memory_saved",
    "memory_loaded",
    # Configuration
    "config_loaded",
    "config_changed",
})


def validate_hook_config(hook: HookConfig) -> HookValidationResult:
    """Validate a single HookConfig against known hook events.

    Returns a HookValidationResult with any errors or warnings.
    """
    errors: list[str] = []
    warnings: list[str] = []

    if not hook.name:
        errors.append("Hook name must not be empty")
    if not hook.event:
        errors.append("Hook event must not be empty")
    elif hook.event not in KNOWN_HOOK_EVENTS:
        warnings.append(
            f"Unknown hook event '{hook.event}'. "
            f"Known events: {', '.join(sorted(KNOWN_HOOK_EVENTS))}"
        )
    if hook.handler_module and not hook.handler_module.count("."):
        warnings.append(
            f"handler_module '{hook.handler_module}' may not be a valid dotted path"
        )

    return HookValidationResult(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
    )


def _parse_hook_entry(name: str, data: dict[str, Any]) -> HookConfig:
    """Parse a single hook config entry from a dict."""
    return HookConfig(
        name=name,
        event=data.get("event", ""),
        handler_module=data.get("handler_module", data.get("handler", "")),
        priority=data.get("priority", 0),
        enabled=data.get("enabled", True),
        config=data.get("config", {}),
    )


def load_hooks_from_dict(data: dict[str, Any]) -> list[HookConfig]:
    """Parse hook configurations from a dict.

    Supports two formats:
    - Flat: {"hooks": {"hook_name": {"event": "...", ...}}}
    - List: {"hooks": [{"name": "...", "event": "...", ...}, ...]}
    """
    hooks_data = data.get("hooks", data)
    configs: list[HookConfig] = []

    if isinstance(hooks_data, list):
        for entry in hooks_data:
            if isinstance(entry, dict):
                name = entry.get("name", entry.get("id", ""))
                if name:
                    configs.append(_parse_hook_entry(name, entry))
    elif isinstance(hooks_data, dict):
        for name, entry in hooks_data.items():
            if isinstance(entry, dict):
                configs.append(_parse_hook_entry(name, entry))

    return configs


def load_hooks_from_file(path: str | Path) -> list[HookConfig]:
    """Load hook configurations from a YAML or JSON file.

    Supports .yaml, .yml, and .json extensions.
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Hook config file not found: {p}")

    content = p.read_text(encoding="utf-8")

    if p.suffix in (".json",):
        data = json.loads(content)
    else:
        try:
            import yaml
            data = yaml.safe_load(content)
        except ImportError:
            # Fallback: parse as JSON
            data = json.loads(content)

    if not isinstance(data, dict):
        raise ValueError(f"Hook config must be a mapping, got {type(data).__name__}")

    return load_hooks_from_dict(data)


def resolve_handler(handler_module: str) -> Any | None:
    """Resolve a dotted handler path to a callable.

    Returns None if the module or attribute cannot be found.
    """
    if not handler_module:
        return None
    try:
        parts = handler_module.rsplit(".", 1)
        if len(parts) == 2:
            mod_name, attr_name = parts
            import importlib
            mod = importlib.import_module(mod_name)
            return getattr(mod, attr_name, None)
        return None
    except Exception:
        return None


class HookConfigComponent:
    """Host-plane hook configuration service.

    Provides declarative hook configuration loading from YAML/JSON files,
    validation against known hook events, and registration of configured
    hooks into the active hook registry.

    inject = ["hooks", "parent"]
    """

    inject = ["hooks", "parent"]

    def __init__(self) -> None:
        self._configs: dict[str, HookConfig] = {}

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        # Load hook configs from a file if specified
        config_path = cfg.get("config_path")
        if config_path:
            try:
                loaded = load_hooks_from_file(config_path)
                for hc in loaded:
                    self._configs[hc.name] = hc
                logger.info("Loaded %d hook configs from %s", len(loaded), config_path)
            except Exception as exc:
                logger.warning("Failed to load hook configs from %s: %s", config_path, exc)

        disposers: list[Any] = []

        # Register enabled hooks that have handler modules
        for hc in self._configs.values():
            if not hc.enabled or not hc.handler_module:
                continue
            handler = resolve_handler(hc.handler_module)
            if handler is None:
                logger.warning("Hook '%s': handler '%s' not found", hc.name, hc.handler_module)
                continue
            try:
                disp = ctx.on(ctx.hooks, hc.event, handler)
                disposers.append(disp)
                logger.debug("Registered hook '%s' on event '%s'", hc.name, hc.event)
            except Exception as exc:
                logger.warning("Hook '%s': failed to register: %s", hc.name, exc)

        service = {
            "load_hooks": lambda data: load_hooks_from_dict({"hooks": data}),
            "load_hooks_from_file": load_hooks_from_file,
            "validate_hook_config": validate_hook_config,
            "get_hook_configs": lambda: dict(self._configs),
            "register_hook_config": lambda hc: self._configs.update({hc.name: hc}),
            "KNOWN_HOOK_EVENTS": KNOWN_HOOK_EVENTS,
            "HookConfig": HookConfig,
            "HookValidationResult": HookValidationResult,
        }
        dispose_register = ctx.parent.register("hook_config", service)

        def dispose() -> None:
            for d in disposers:
                d()
            dispose_register()

        return dispose


component = HookConfigComponent()