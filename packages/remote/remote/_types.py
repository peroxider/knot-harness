"""Bridge types for the remote CCR WebSocket client.

Vendored from clawcodex ``src/bridge/`` — close codes, permission response
types, and SDK control request types. Self-contained to avoid depending on
the full clawcodex bridge subsystem.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Final, Literal, TypedDict, Union


# ── Close codes (from clawcodex_ext/bridge/close_codes.py) ──

WS_CLOSE_PERMANENT_UNAUTHORIZED: Final = 4003
WS_CLOSE_SESSION_NOT_FOUND: Final = 4001


# ── Messaging types (from clawcodex_ext/bridge/messaging.py) ──

@dataclass(frozen=True)
class AllowResponse:
    """Permission allow with possibly-rewritten input."""
    updated_input: dict[str, Any] = field(default_factory=dict)
    behavior: str = "allow"


@dataclass(frozen=True)
class DenyResponse:
    """Permission deny with a user-visible message."""
    message: str
    behavior: str = "deny"


RemotePermissionResponse = Union[AllowResponse, DenyResponse]


# ── SDK types (from clawcodex_ext/bridge/sdk_types.py) ──

class SDKControlPermissionRequest(TypedDict, total=False):
    """``can_use_tool`` payload — permission request from the server."""
    subtype: Literal["can_use_tool"]
    tool_name: str
    tool_use_id: str
    tool_input: dict[str, Any]


def normalize_control_message_keys(value: object) -> object:
    """Walk wire payload and normalize known camelCase keys to snake_case.

    Recurses into nested dicts and lists. Unknown keys pass through.
    """
    _CAMEL_TO_SNAKE = {
        "toolName": "tool_name",
        "toolUseId": "tool_use_id",
        "toolInput": "tool_input",
        "requestId": "request_id",
        "sessionId": "session_id",
        "parentToolUseId": "parent_tool_use_id",
        "updatedInput": "updated_input",
        "organizationUuid": "organization_uuid",
    }
    if isinstance(value, list):
        return [normalize_control_message_keys(item) for item in value]
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, val in value.items():
            new_key = _CAMEL_TO_SNAKE.get(key, key)
            result[new_key] = normalize_control_message_keys(val)
        return result
    return value


def remote_permission_response_from_dict(payload: dict[str, Any]) -> RemotePermissionResponse:
    """Wire-format → RemotePermissionResponse."""
    behavior = payload.get("behavior")
    if behavior == "allow":
        updated = payload.get("updated_input") or payload.get("updatedInput") or {}
        if not isinstance(updated, dict):
            raise ValueError(
                f"allow response: updated_input must be dict, got {type(updated).__name__}"
            )
        return AllowResponse(updated_input=updated)
    if behavior == "deny":
        return DenyResponse(message=str(payload.get("message", "")))
    raise ValueError(f"unknown permission behavior: {behavior!r}")


__all__ = [
    "AllowResponse",
    "DenyResponse",
    "RemotePermissionResponse",
    "SDKControlPermissionRequest",
    "WS_CLOSE_PERMANENT_UNAUTHORIZED",
    "WS_CLOSE_SESSION_NOT_FOUND",
    "normalize_control_message_keys",
    "remote_permission_response_from_dict",
]