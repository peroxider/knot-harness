"""Configuration utilities — YAML/JSON loading and config resolution.

Provides reusable config loading and merging utilities for plugins that
need to read external configuration files. Supports YAML, JSON, and
environment variable substitution.

Registered as ``ctx.configuration`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


_ENV_VAR_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)")
_ENV_VAR_DEFAULT_PATTERN = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*):-([^}]*)\}")


def resolve_env_vars(text: str, *, env: dict[str, str] | None = None) -> str:
    """Replace ``${VAR}``, ``$VAR``, and ``${VAR:-default}`` with environment values."""
    if env is None:
        env = dict(os.environ)

    def _replace_default(m: re.Match) -> str:
        return env.get(m.group(1), m.group(2))

    text = _ENV_VAR_DEFAULT_PATTERN.sub(_replace_default, text)

    def _replace(m: re.Match) -> str:
        var_name = m.group(1) or m.group(2)
        return env.get(var_name, m.group(0))

    return _ENV_VAR_PATTERN.sub(_replace, text)


def resolve_env_vars_in_dict(
    data: dict[str, Any],
    *,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Recursively resolve env vars in all string values of a dict."""
    result: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            result[key] = resolve_env_vars(value, env=env)
        elif isinstance(value, dict):
            result[key] = resolve_env_vars_in_dict(value, env=env)
        elif isinstance(value, list):
            result[key] = [
                resolve_env_vars(item, env=env) if isinstance(item, str)
                else resolve_env_vars_in_dict(item, env=env) if isinstance(item, dict)
                else item
                for item in value
            ]
        else:
            result[key] = value
    return result


def load_yaml(path: str | Path) -> dict[str, Any]:
    """Load a YAML configuration file. Requires PyYAML."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    if path.suffix == ".json":
        return load_json(path)

    try:
        import yaml
    except ImportError:
        raise ImportError(
            "PyYAML is required to load YAML config files. "
            "Install with: pip install pyyaml"
        )

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"Expected a YAML mapping, got {type(data).__name__}")
    return data


def load_json(path: str | Path) -> dict[str, Any]:
    """Load a JSON configuration file."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object, got {type(data).__name__}")
    return data


def merge_configs(*configs: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge multiple config dicts. Later dicts override earlier ones."""
    result: dict[str, Any] = {}
    for config in configs:
        for key, value in config.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = merge_configs(result[key], value)
            else:
                result[key] = value
    return result


def find_config_file(
    name: str,
    *,
    search_paths: list[str | Path] | None = None,
    cwd: str | Path | None = None,
) -> Path | None:
    """Search for a config file by name in standard locations.

    Search order:
    1. Explicit search_paths
    2. Current working directory
    3. ``~/.config/knot/``
    4. ``~/.knot/``
    """
    if search_paths is None:
        search_paths = []

    cwd = Path(cwd) if cwd else Path.cwd()

    all_paths = [Path(p) for p in search_paths]
    all_paths.append(cwd)
    all_paths.append(Path.home() / ".config" / "knot")
    all_paths.append(Path.home() / ".knot")

    for directory in all_paths:
        candidate = directory / name
        if candidate.is_file():
            return candidate

    return None


class ConfigurationComponent:
    """Agent-plane configuration utilities service.

    Provides reusable config loading, merging, and env-var resolution
    for plugins that need to read external configuration files.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "load_yaml": load_yaml,
            "load_json": load_json,
            "merge_configs": merge_configs,
            "resolve_env_vars": resolve_env_vars,
            "resolve_env_vars_in_dict": resolve_env_vars_in_dict,
            "find_config_file": find_config_file,
        }
        dispose = ctx.parent.register("configuration", service)
        return dispose


component = ConfigurationComponent()