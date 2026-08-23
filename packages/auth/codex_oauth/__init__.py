"""OpenAI Codex ChatGPT OAuth — cordis plugin.

Device-code OAuth flow against ``auth.openai.com`` with AES-256-GCM
encrypted token storage at ``~/.knot-harness/auth.json``.

Optional dependencies:
    - ``httpx`` — HTTP client for device-code flow
    - ``cryptography`` — AES-256-GCM encryption for at-rest token storage

If either dependency is unavailable at runtime, the component logs a
warning and registers a no-op stub. All functions are exposed as callable
attributes on ``ctx.codex_oauth``.

Config keys: none.
"""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


class CodexOAuthComponent:
    """Agent-plane component for OpenAI Codex ChatGPT OAuth.

    Provides encrypted token storage and device-code OAuth flow so the
    agent can authenticate against the Codex backend.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        # Check optional dependencies.
        missing = []
        try:
            import httpx  # noqa: F401
        except ImportError:
            missing.append("httpx")
        try:
            import cryptography  # noqa: F401
        except ImportError:
            missing.append("cryptography")

        if missing:
            logger.warning(
                "codex-oauth disabled: missing optional dependencies: %s",
                ", ".join(missing),
            )
            dispose = ctx.parent.register("codex_oauth", {
                "available": False,
                "missing_deps": missing,
            })
            return dispose

        # Lazy-import so the module-level cryptography/hashing code only
        # runs when deps are available.
        from ._store import (
            CodexAuthRecord,
            CodexOAuthTokens,
            delete_codex_tokens,
            get_auth_file,
            import_codex_cli_tokens,
            logout,
            read_codex_tokens,
            save_codex_tokens,
            zeroize_auth,
        )
        from ._flow import (
            CodexAuthError,
            CodexAuthStatus,
            CodexDeviceFlow,
            CodexRuntimeCredentials,
            exchange_codex_authorization,
            get_codex_auth_status,
            login_codex_device_flow,
            poll_codex_device_flow,
            resolve_codex_runtime_credentials,
            start_codex_device_flow,
        )

        dispose = ctx.parent.register("codex_oauth", {
            "available": True,
            # Store
            "get_auth_file": get_auth_file,
            "read_codex_tokens": read_codex_tokens,
            "save_codex_tokens": save_codex_tokens,
            "delete_codex_tokens": delete_codex_tokens,
            "import_codex_cli_tokens": import_codex_cli_tokens,
            "logout": logout,
            "zeroize_auth": zeroize_auth,
            # Flow
            "start_codex_device_flow": start_codex_device_flow,
            "poll_codex_device_flow": poll_codex_device_flow,
            "exchange_codex_authorization": exchange_codex_authorization,
            "login_codex_device_flow": login_codex_device_flow,
            "resolve_codex_runtime_credentials": resolve_codex_runtime_credentials,
            "get_codex_auth_status": get_codex_auth_status,
            # Types
            "CodexOAuthTokens": CodexOAuthTokens,
            "CodexAuthRecord": CodexAuthRecord,
            "CodexDeviceFlow": CodexDeviceFlow,
            "CodexRuntimeCredentials": CodexRuntimeCredentials,
            "CodexAuthStatus": CodexAuthStatus,
            "CodexAuthError": CodexAuthError,
        })
        return dispose


component = CodexOAuthComponent()