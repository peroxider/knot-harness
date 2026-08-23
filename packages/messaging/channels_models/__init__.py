"""Channels Models: messaging channel data types and send results.

Provides data models for the channels messaging system:
``ChannelMessage``, ``ChannelConfig``, ``ChannelSendResult``,
``ChannelHealth``, ``ValidationResult``, and associated enums
(``ChannelType``, ``MessageLevel``, ``SendStatus``, ``ErrorCategory``,
``CircuitState``) plus exceptions and retry classification constants.

All types are self-contained dataclasses/enums with no external
dependencies — pure data contracts for channel adapters.

Ported from ``clawcodex_ext/services/channels/`` (models.py, exceptions.py,
results.py).

Registered as ``ctx.channels_models`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


# ── Enums ──


class ChannelType(str, Enum):
    FEISHU = "feishu"
    SLACK = "slack"
    DISCORD = "discord"
    WECHAT = "wechat"
    MCP_PUSH = "mcp_push"


class MessageLevel(str, Enum):
    INFO = "info"
    WARN = "warn"
    ERROR = "error"
    SUCCESS = "success"


class SendStatus(str, Enum):
    """Outcome of a single send attempt (or the terminal attempt)."""

    SUCCESS = "success"
    FAILED = "failed"
    RETRYABLE_ERROR = "retryable_error"
    NONRETRYABLE_ERROR = "nonretryable_error"
    UNSUPPORTED = "unsupported"
    RATE_LIMITED = "rate_limited"
    ENQUEUED = "enqueued"


class ErrorCategory(str, Enum):
    """Coarse error classification driving retry decisions."""

    NONE = "none"
    NETWORK = "network"
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    SERVER_ERROR = "server_error"
    CLIENT_ERROR = "client_error"
    AUTH = "auth"
    NOT_FOUND = "not_found"
    FORMAT = "format"
    UNSUPPORTED_MEDIA = "unsupported_media"
    CIRCUIT_OPEN = "circuit_open"
    UNKNOWN = "unknown"


class CircuitState(str, Enum):
    """Adapter connection-fuse state."""

    CLOSED = "closed"
    OPEN = "circuit_open"


# ── Retry Classification ──

RETRYABLE_CATEGORIES: frozenset[ErrorCategory] = frozenset({
    ErrorCategory.NETWORK,
    ErrorCategory.TIMEOUT,
    ErrorCategory.RATE_LIMIT,
    ErrorCategory.SERVER_ERROR,
})

NONRETRYABLE_CATEGORIES: frozenset[ErrorCategory] = frozenset({
    ErrorCategory.CLIENT_ERROR,
    ErrorCategory.AUTH,
    ErrorCategory.NOT_FOUND,
    ErrorCategory.FORMAT,
    ErrorCategory.UNSUPPORTED_MEDIA,
    ErrorCategory.CIRCUIT_OPEN,
})


# ── Exceptions ──


class ChannelError(RuntimeError):
    """Base error for channel operations."""


class InvalidWebhookURLError(ChannelError):
    """Raised when a webhook URL is malformed or has wrong scheme."""


class WebhookSecretMissingError(ChannelError):
    """Raised when a channel requires a signing secret but none was configured."""


class TransportError(ChannelError):
    """Raised when the underlying HTTP transport fails."""


class ChannelNotFoundError(ChannelError):
    """Raised when sending to an unregistered channel name."""


class ChannelDisabledError(ChannelError):
    """Raised when sending to a registered but disabled channel."""


# ── Data Models ──


@dataclass
class ChannelMessage:
    """A single message to be sent through a channel.

    Parameters:
        text: Message body.
        level: Severity/type of the message.
        title: Optional title.
        markdown: Whether the text is Markdown-formatted.
        attachments: Optional list of attachment dicts.
        metadata: Optional free-form metadata.
    """

    text: str
    level: MessageLevel = MessageLevel.INFO
    title: str | None = None
    markdown: bool = True
    attachments: list[dict[str, Any]] | None = None
    metadata: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("ChannelMessage.text must be a string")
        if not self.text:
            raise ValueError("ChannelMessage.text must be non-empty")
        if len(self.text) > 30_000:
            raise ValueError("ChannelMessage.text exceeds 30000 character safety cap")
        if self.title is not None and not isinstance(self.title, str):
            raise TypeError("ChannelMessage.title must be a string or None")
        if self.title is not None and len(self.title) > 200:
            raise ValueError("ChannelMessage.title exceeds 200 character safety cap")
        if self.attachments is not None and not isinstance(self.attachments, list):
            raise TypeError("ChannelMessage.attachments must be a list or None")
        if self.metadata is not None and not isinstance(self.metadata, dict):
            raise TypeError("ChannelMessage.metadata must be a dict or None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "level": self.level.value,
            "title": self.title,
            "markdown": self.markdown,
            "attachments": list(self.attachments) if self.attachments is not None else None,
            "metadata": dict(self.metadata) if self.metadata is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChannelMessage:
        if not isinstance(data, dict):
            raise ValueError("ChannelMessage data must be a dict")
        level = data.get("level", MessageLevel.INFO.value)
        if not isinstance(level, str):
            raise ValueError("ChannelMessage.level must be a string")
        return cls(
            text=str(data["text"]),
            level=MessageLevel(level),
            title=data.get("title"),
            markdown=bool(data.get("markdown", True)),
            attachments=data.get("attachments"),
            metadata=data.get("metadata"),
        )


@dataclass
class ChannelConfig:
    """Configuration for a single channel adapter.

    Parameters:
        type: Channel type (feishu, slack, discord, etc.).
        webhook_url: Webhook URL for outbound messages.
        name: Unique channel name.
        enabled: Whether the channel is active.
        extra: Optional channel-specific configuration.
    """

    type: ChannelType
    webhook_url: str = ""
    name: str = ""
    enabled: bool = True
    extra: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.type, ChannelType):
            raise TypeError("ChannelConfig.type must be a ChannelType")
        if not isinstance(self.webhook_url, str):
            raise ValueError("ChannelConfig.webhook_url must be a string")
        if not self.webhook_url:
            mode = str((self.extra or {}).get("connection_mode") or "").lower()
            if not (self.type is ChannelType.FEISHU and mode):
                raise ValueError("ChannelConfig.webhook_url must be a non-empty string")
        if not isinstance(self.name, str):
            raise ValueError("ChannelConfig.name must be a string")
        if self.extra is not None and not isinstance(self.extra, dict):
            raise TypeError("ChannelConfig.extra must be a dict or None")

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type.value,
            "webhook_url": self.webhook_url,
            "name": self.name,
            "enabled": self.enabled,
            "extra": dict(self.extra) if self.extra is not None else None,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ChannelConfig:
        if not isinstance(data, dict):
            raise ValueError("ChannelConfig data must be a dict")
        return cls(
            type=ChannelType(str(data["type"])),
            webhook_url=str(data.get("webhook_url") or ""),
            name=str(data["name"]),
            enabled=bool(data.get("enabled", True)),
            extra=data.get("extra"),
        )


@dataclass
class ChannelSendResult:
    """Uniform send result returned by every channel adapter.

    Parameters:
        ok: Whether the send was successful.
        status: Outcome status.
        channel_id: The channel that was targeted.
        error_category: Coarse error classification.
        provider_receipt: Optional provider-side receipt/message ID.
        message: Human-readable status message.
        attempts: Number of send attempts made.
        raw: Raw provider response data.
    """

    ok: bool
    status: SendStatus
    channel_id: str
    error_category: ErrorCategory = ErrorCategory.NONE
    provider_receipt: str | None = None
    message: str | None = None
    attempts: int = 1
    raw: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, SendStatus):
            raise TypeError("ChannelSendResult.status must be a SendStatus")
        if not isinstance(self.error_category, ErrorCategory):
            raise TypeError("ChannelSendResult.error_category must be an ErrorCategory")
        if self.attempts < 1:
            raise ValueError("ChannelSendResult.attempts must be >= 1")

    @property
    def retryable(self) -> bool:
        """Whether a failed result may be retried per its category."""
        if self.ok:
            return False
        if self.status is SendStatus.RATE_LIMITED:
            return False
        return self.error_category in RETRYABLE_CATEGORIES

    @classmethod
    def success(
        cls,
        channel_id: str,
        *,
        provider_receipt: str | None = None,
        attempts: int = 1,
        raw: dict[str, Any] | None = None,
    ) -> ChannelSendResult:
        return cls(
            ok=True,
            status=SendStatus.SUCCESS,
            channel_id=channel_id,
            provider_receipt=provider_receipt,
            attempts=attempts,
            raw=raw,
        )

    @classmethod
    def enqueued(
        cls,
        channel_id: str,
        *,
        message: str | None = None,
        attempts: int = 1,
        raw: dict[str, Any] | None = None,
    ) -> ChannelSendResult:
        return cls(
            ok=True,
            status=SendStatus.ENQUEUED,
            channel_id=channel_id,
            message=message,
            attempts=attempts,
            raw=raw,
        )

    @classmethod
    def retryable_error(
        cls,
        channel_id: str,
        *,
        message: str,
        category: ErrorCategory,
        attempts: int = 1,
        raw: dict[str, Any] | None = None,
    ) -> ChannelSendResult:
        if category not in RETRYABLE_CATEGORIES:
            raise ValueError(f"{category!r} is not a retryable category; use nonretryable_error")
        return cls(
            ok=False,
            status=SendStatus.RETRYABLE_ERROR,
            channel_id=channel_id,
            error_category=category,
            message=message,
            attempts=attempts,
            raw=raw,
        )

    @classmethod
    def rate_limited(
        cls,
        channel_id: str,
        *,
        message: str,
        attempts: int = 1,
        raw: dict[str, Any] | None = None,
    ) -> ChannelSendResult:
        return cls(
            ok=False,
            status=SendStatus.RATE_LIMITED,
            channel_id=channel_id,
            error_category=ErrorCategory.RATE_LIMIT,
            message=message,
            attempts=attempts,
            raw=raw,
        )

    @classmethod
    def nonretryable_error(
        cls,
        channel_id: str,
        *,
        message: str,
        category: ErrorCategory = ErrorCategory.UNKNOWN,
        status: SendStatus = SendStatus.NONRETRYABLE_ERROR,
        attempts: int = 1,
        raw: dict[str, Any] | None = None,
    ) -> ChannelSendResult:
        return cls(
            ok=False,
            status=status,
            channel_id=channel_id,
            error_category=category,
            message=message,
            attempts=attempts,
            raw=raw,
        )

    @classmethod
    def unsupported(
        cls,
        channel_id: str,
        *,
        message: str,
        attempts: int = 1,
    ) -> ChannelSendResult:
        return cls(
            ok=False,
            status=SendStatus.UNSUPPORTED,
            channel_id=channel_id,
            error_category=ErrorCategory.NONE,
            message=message,
            attempts=attempts,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status.value,
            "channel_id": self.channel_id,
            "error_category": self.error_category.value,
            "provider_receipt": self.provider_receipt,
            "message": self.message,
            "attempts": self.attempts,
            "raw": dict(self.raw) if self.raw is not None else None,
        }


@dataclass
class ChannelHealth:
    """Health-check result exposed by every channel adapter.

    Parameters:
        healthy: Whether the channel is operational.
        channel_id: The channel identifier.
        circuit_state: Current circuit breaker state.
        last_error: Most recent error message.
        last_poll_at: Timestamp of last inbound poll.
        last_inbound_at: Timestamp of last received message.
        last_outbound_at: Timestamp of last sent message.
        consecutive_failures: Count of consecutive failures.
        account_status: Optional account status string.
        queue_depth: Optional pending message queue depth.
        extra: Additional adapter-specific data.
    """

    healthy: bool
    channel_id: str
    circuit_state: str = "closed"
    last_error: str | None = None
    last_poll_at: float | None = None
    last_inbound_at: float | None = None
    last_outbound_at: float | None = None
    consecutive_failures: int = 0
    account_status: str | None = None
    queue_depth: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "healthy": self.healthy,
            "channel_id": self.channel_id,
            "circuit_state": self.circuit_state,
            "last_error": self.last_error,
            "last_poll_at": self.last_poll_at,
            "last_inbound_at": self.last_inbound_at,
            "last_outbound_at": self.last_outbound_at,
            "consecutive_failures": self.consecutive_failures,
            "account_status": self.account_status,
            "queue_depth": self.queue_depth,
            "extra": dict(self.extra) if self.extra else {},
        }


@dataclass
class ValidationResult:
    """Result of ``ChannelAdapter.validate_config``.

    Parameters:
        ok: Whether validation passed.
        errors: List of validation error messages.
    """

    ok: bool
    errors: list[str] = field(default_factory=list)

    @classmethod
    def ok_result(cls) -> ValidationResult:
        return cls(ok=True, errors=[])

    @classmethod
    def fail(cls, errors: list[str] | str) -> ValidationResult:
        if isinstance(errors, str):
            errors = [errors]
        return cls(ok=False, errors=list(errors))


# ── Cordis Component ──

class ChannelsModelsComponent:
    """Agent-plane channel messaging data models.

    Provides ``ChannelMessage``, ``ChannelConfig``, ``ChannelSendResult``,
    ``ChannelHealth``, ``ValidationResult``, associated enums, exceptions,
    and retry classification constants for channel adapters.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "ChannelType": ChannelType,
            "MessageLevel": MessageLevel,
            "SendStatus": SendStatus,
            "ErrorCategory": ErrorCategory,
            "CircuitState": CircuitState,
            "ChannelMessage": ChannelMessage,
            "ChannelConfig": ChannelConfig,
            "ChannelSendResult": ChannelSendResult,
            "ChannelHealth": ChannelHealth,
            "ValidationResult": ValidationResult,
            "ChannelError": ChannelError,
            "InvalidWebhookURLError": InvalidWebhookURLError,
            "WebhookSecretMissingError": WebhookSecretMissingError,
            "TransportError": TransportError,
            "ChannelNotFoundError": ChannelNotFoundError,
            "ChannelDisabledError": ChannelDisabledError,
            "RETRYABLE_CATEGORIES": RETRYABLE_CATEGORIES,
            "NONRETRYABLE_CATEGORIES": NONRETRYABLE_CATEGORIES,
        }
        dispose = ctx.parent.register("channels_models", service)
        return dispose


component = ChannelsModelsComponent()