"""claude.ai OAuth token helpers — cordis plugin.

Env-var-based OAuth token stubs. Reads from environment variables:
  CLAUDE_AI_OAUTH_ACCESS_TOKEN, CLAUDE_AI_OAUTH_REFRESH_TOKEN,
  CLAUDE_AI_OAUTH_EXPIRES_AT, CLAUDE_AI_OAUTH_SCOPES,
  CLAUDE_AI_ORG_UUID, CLAUDE_AI_SUBSCRIBER

Registered as ``ctx.claude_ai_auth``.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

ENV_ACCESS_TOKEN = "CLAUDE_AI_OAUTH_ACCESS_TOKEN"
ENV_REFRESH_TOKEN = "CLAUDE_AI_OAUTH_REFRESH_TOKEN"
ENV_EXPIRES_AT = "CLAUDE_AI_OAUTH_EXPIRES_AT"
ENV_SCOPES = "CLAUDE_AI_OAUTH_SCOPES"
ENV_ORG_UUID = "CLAUDE_AI_ORG_UUID"
ENV_SUBSCRIBER_OVERRIDE = "CLAUDE_AI_SUBSCRIBER"
ENV_REFRESH_FAILED = "CLAUDE_AI_OAUTH_REFRESH_FAILED"

_PROFILE_SCOPE = "user:profile"
_INFERENCE_SCOPE = "user:inference"
_REFRESH_BUFFER_SECONDS = 60.0


@dataclass
class OAuthTokens:
    access_token: str
    refresh_token: str = ""
    token_type: str = "Bearer"
    expires_at: float = 0.0
    scope: str = ""

    @property
    def is_expired(self) -> bool:
        return self.expires_at > 0 and time.time() >= self.expires_at


@dataclass(frozen=True)
class OAuthAccountInfo:
    organization_uuid: str | None
    email_address: str | None = None
    is_subscriber: bool | None = None


def get_claude_ai_oauth_tokens() -> OAuthTokens | None:
    access_token = os.environ.get(ENV_ACCESS_TOKEN)
    if not access_token:
        return None
    refresh_token = os.environ.get(ENV_REFRESH_TOKEN, "")
    expires_at_raw = os.environ.get(ENV_EXPIRES_AT)
    if expires_at_raw:
        try:
            expires_at = float(expires_at_raw)
        except ValueError:
            expires_at = 0.0
    else:
        expires_at = 0.0
    scope = os.environ.get(ENV_SCOPES, "")
    return OAuthTokens(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="Bearer",
        expires_at=expires_at,
        scope=scope,
    )


def get_oauth_account_info() -> OAuthAccountInfo | None:
    org_uuid = os.environ.get(ENV_ORG_UUID)
    if not org_uuid:
        return None
    return OAuthAccountInfo(
        organization_uuid=org_uuid,
        email_address=None,
        is_subscriber=_subscriber_override(),
    )


def is_claude_ai_subscriber() -> bool:
    override = _subscriber_override()
    if override is not None:
        return override
    tokens = get_claude_ai_oauth_tokens()
    if tokens is None or not tokens.scope:
        return False
    return _INFERENCE_SCOPE in tokens.scope.split()


def has_profile_scope() -> bool:
    tokens = get_claude_ai_oauth_tokens()
    if tokens is None:
        return False
    if not tokens.scope:
        return False
    return _PROFILE_SCOPE in tokens.scope.split()


def _subscriber_override() -> bool | None:
    raw = os.environ.get(ENV_SUBSCRIBER_OVERRIDE)
    if raw is None:
        return None
    return raw.lower() in ("1", "true", "yes", "on")


class ClaudeAIAuthComponent:
    """Agent-plane component for claude.ai OAuth token helpers.

    Env-var stubs until persistent keychain storage is implemented.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        dispose = ctx.parent.register("claude_ai_auth", {
            "get_oauth_tokens": get_claude_ai_oauth_tokens,
            "get_account_info": get_oauth_account_info,
            "is_subscriber": is_claude_ai_subscriber,
            "has_profile_scope": has_profile_scope,
            "OAuthTokens": OAuthTokens,
            "OAuthAccountInfo": OAuthAccountInfo,
        })
        return dispose


component = ClaudeAIAuthComponent()
