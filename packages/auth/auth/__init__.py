"""API key management — cordis plugin.

Load order: env var → config file → keychain (macOS).

Registered as ``ctx.api_key_auth``.

Config keys: none (uses environment variables and cordis config).
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from typing import Any, Literal

logger = logging.getLogger(__name__)

ApiKeySource = Literal["env", "config", "keychain", "oauth", "unknown"]

_ANTHROPIC_KEY_ENV_VARS = ("ANTHROPIC_API_KEY", "CLAUDE_API_KEY")
_OPENAI_KEY_ENV_VARS = ("OPENAI_API_KEY",)
_AWS_KEY_ENV_VARS = ("AWS_ACCESS_KEY_ID",)
_GEMINI_KEY_ENV_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
_OPENROUTER_KEY_ENV_VARS = ("OPENROUTER_API_KEY",)
_DEEPSEEK_KEY_ENV_VARS = ("DEEPSEEK_API_KEY",)

_PROVIDER_ENV_VARS: dict[str, tuple[str, ...]] = {
    "anthropic": _ANTHROPIC_KEY_ENV_VARS,
    "openai": _OPENAI_KEY_ENV_VARS,
    "aws": _AWS_KEY_ENV_VARS,
    "gemini": _GEMINI_KEY_ENV_VARS,
    "openrouter": _OPENROUTER_KEY_ENV_VARS,
    "deepseek": _DEEPSEEK_KEY_ENV_VARS,
}

_KEY_PATTERNS: dict[str, re.Pattern[str]] = {
    "anthropic": re.compile(r"^sk-ant-[a-zA-Z0-9_-]{20,}$"),
    "openai": re.compile(r"^sk-[a-zA-Z0-9_-]{20,}$"),
    "openrouter": re.compile(r"^sk-or-[a-zA-Z0-9_-]{20,}$"),
    "deepseek": re.compile(r"^sk-[a-zA-Z0-9_-]{20,}$"),
}


@dataclass(frozen=True)
class ApiKeyInfo:
    key: str
    provider: str
    source: ApiKeySource
    is_valid_format: bool


def load_api_key(provider: str = "anthropic") -> ApiKeyInfo | None:
    # 1. Environment variables
    env_vars = _PROVIDER_ENV_VARS.get(provider, ())
    for var in env_vars:
        value = os.environ.get(var)
        if value:
            return ApiKeyInfo(
                key=value,
                provider=provider,
                source="env",
                is_valid_format=validate_api_key(value, provider),
            )

    # 2. Config file
    try:
        from knot_harness.packages.configuration.configuration import get_config
        config = get_config()
        providers = config.get("providers", {})
        provider_cfg = providers.get(provider, {})
        key = provider_cfg.get("api_key", "")
        if key:
            return ApiKeyInfo(
                key=key,
                provider=provider,
                source="config",
                is_valid_format=validate_api_key(key, provider),
            )
    except Exception:
        pass

    # 3. Keychain (macOS only, best-effort)
    key = _load_from_keychain(provider)
    if key:
        return ApiKeyInfo(
            key=key,
            provider=provider,
            source="keychain",
            is_valid_format=validate_api_key(key, provider),
        )

    return None


def validate_api_key(key: str, provider: str = "anthropic") -> bool:
    if not key:
        return False
    pattern = _KEY_PATTERNS.get(provider)
    if pattern:
        return bool(pattern.match(key))
    return len(key) >= 10


def get_api_key_source(provider: str = "anthropic") -> ApiKeySource:
    env_vars = _PROVIDER_ENV_VARS.get(provider, ())
    for var in env_vars:
        if os.environ.get(var):
            return "env"
    try:
        from knot_harness.packages.configuration.configuration import get_config
        config = get_config()
        key = config.get("providers", {}).get(provider, {}).get("api_key", "")
        if key:
            return "config"
    except Exception:
        pass
    return "unknown"


def _load_from_keychain(provider: str) -> str | None:
    import platform
    if platform.system() != "Darwin":
        return None
    try:
        import subprocess
        service = f"knot-harness-{provider}"
        result = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-w"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except Exception:
        pass
    return None


class ApiKeyAuthComponent:
    """Agent-plane component for API key management.

    Provides API key loading and validation across all providers.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("api_key_auth", {
            "load_api_key": load_api_key,
            "validate_api_key": validate_api_key,
            "get_api_key_source": get_api_key_source,
            "ApiKeyInfo": ApiKeyInfo,
            "ApiKeySource": ApiKeySource,
        })
        return dispose


component = ApiKeyAuthComponent()