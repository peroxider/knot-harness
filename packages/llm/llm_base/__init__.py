"""LLM base provider interface: abstract base class and shared types.

Defines the canonical interface that all LLM provider plugins must implement,
along with common message/response/tool-call datatypes and configuration.
Provider plugins (llm-deepseek, llm-anthropic, llm-openai) subclass
``BaseProvider`` and register with the LLM registry.

Registered as ``ctx.llm_base`` on the Host plane.

inject = ["parent"]
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class ProviderStatus(Enum):
    """Operational status of an LLM provider."""

    UNKNOWN = "unknown"
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"
    RATE_LIMITED = "rate_limited"


class MessageRole(Enum):
    """Roles in an LLM conversation."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass
class ToolCall:
    """A tool call requested by the LLM in a response."""

    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """The result of executing a tool call, sent back to the LLM."""

    tool_call_id: str
    content: str
    error: str | None = None


@dataclass
class LLMMessage:
    """A single message in an LLM conversation.

    Parameters:
        role: The role of the message sender (system, user, assistant, tool).
        content: The text content of the message.
        tool_calls: Tool calls requested by the assistant (assistant messages only).
        tool_call_id: The ID of the tool call this result responds to (tool messages only).
        name: The name of the tool that produced this result (tool messages only).
    """

    role: str
    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    tool_call_id: str | None = None
    name: str | None = None

    @classmethod
    def system(cls, content: str) -> LLMMessage:
        """Create a system message."""
        return cls(role=MessageRole.SYSTEM.value, content=content)

    @classmethod
    def user(cls, content: str) -> LLMMessage:
        """Create a user message."""
        return cls(role=MessageRole.USER.value, content=content)

    @classmethod
    def assistant(cls, content: str | None = None, tool_calls: list[ToolCall] | None = None) -> LLMMessage:
        """Create an assistant message, optionally with tool calls."""
        return cls(role=MessageRole.ASSISTANT.value, content=content, tool_calls=tool_calls)

    @classmethod
    def tool(cls, tool_call_id: str, content: str, name: str | None = None, error: str | None = None) -> LLMMessage:
        """Create a tool result message."""
        text = content
        if error:
            text = f"Error: {error}\n\n{content}"
        return cls(role=MessageRole.TOOL.value, content=text, tool_call_id=tool_call_id, name=name)


@dataclass
class TokenUsage:
    """Token usage statistics for an LLM API call."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass
class LLMResponse:
    """A complete response from an LLM API call.

    Parameters:
        content: The text content of the response (may be None if only tool calls).
        tool_calls: Tool calls requested by the model.
        finish_reason: Why the model stopped generating (stop, tool_calls, length, etc.).
        usage: Token usage statistics.
        model: The model that produced this response.
        raw: The raw provider-specific response data.
    """

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str = "stop"
    usage: TokenUsage | None = None
    model: str = ""
    raw: Any = None


@dataclass
class ProviderConfig:
    """Configuration for an LLM provider.

    Parameters:
        model: The model ID to use (e.g. "claude-sonnet-4-6").
        api_key: The API key for authentication.
        base_url: Optional override for the API base URL.
        timeout: Request timeout in seconds.
        max_tokens: Maximum tokens in the response.
        temperature: Sampling temperature (0.0-1.0).
        top_p: Nucleus sampling parameter.
        extra_headers: Additional HTTP headers for API requests.
    """

    model: str = ""
    api_key: str = ""
    base_url: str | None = None
    timeout: float = 120.0
    max_tokens: int = 4096
    temperature: float = 0.0
    top_p: float | None = None
    extra_headers: dict[str, str] = field(default_factory=dict)


class BaseProvider(ABC):
    """Abstract base class for LLM provider adapters.

    All LLM provider plugins must subclass this and implement the abstract
    methods. The provider is responsible for translating the standard
    message/response types to and from the provider-specific API format.

    Parameters:
        config: The provider configuration.
    """

    def __init__(self, config: ProviderConfig | None = None) -> None:
        self._config = config or ProviderConfig()

    @property
    def config(self) -> ProviderConfig:
        return self._config

    @property
    def model(self) -> str:
        return self._config.model

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Unique provider identifier (e.g. 'anthropic', 'openai', 'deepseek')."""
        ...

    @abstractmethod
    async def chat(
        self,
        messages: list[LLMMessage],
        tools: list[dict[str, Any]] | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Send a chat completion request and return a standardized response.

        Parameters:
            messages: The conversation history.
            tools: Optional tool definitions for the model to use.
            **kwargs: Provider-specific overrides.

        Returns:
            An LLMResponse with content, tool calls, usage, and metadata.
        """
        ...

    @abstractmethod
    async def health_check(self) -> ProviderStatus:
        """Check whether the provider is reachable and functional."""
        ...

    def supports_tools(self) -> bool:
        """Whether this provider supports native tool/function calling."""
        return True

    def supports_streaming(self) -> bool:
        """Whether this provider supports streaming responses."""
        return True

    def supports_vision(self) -> bool:
        """Whether this provider supports image inputs."""
        return False

    def get_context_window(self) -> int:
        """Return the maximum context window size in tokens."""
        return 200000

    def estimate_tokens(self, text: str) -> int:
        """Rough token count estimate (4 chars ≈ 1 token)."""
        return max(1, len(text) // 4)


class LlmBaseComponent:
    """Host-plane LLM base interface service.

    Provides the abstract ``BaseProvider`` class and shared datatypes
    (``LLMMessage``, ``LLMResponse``, ``ToolCall``, ``ToolResult``,
    ``ProviderConfig``, ``TokenUsage``, ``ProviderStatus``) that all
    LLM provider plugins use.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "BaseProvider": BaseProvider,
            "LLMMessage": LLMMessage,
            "LLMResponse": LLMResponse,
            "ToolCall": ToolCall,
            "ToolResult": ToolResult,
            "ProviderConfig": ProviderConfig,
            "TokenUsage": TokenUsage,
            "ProviderStatus": ProviderStatus,
            "MessageRole": MessageRole,
        }
        dispose = ctx.parent.register("llm_base", service)
        return dispose


component = LlmBaseComponent()