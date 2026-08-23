"""Provider: Anthropic Claude LLM adapter.

Implements LlmAdapter for the Anthropic Messages API.
Supports Kimi and other Anthropic-compatible endpoints via base_url.
"""

from __future__ import annotations

import json
import os
from typing import Any, Iterator

from knot_harness.packages.llm.llm.adapter import (
    KIND_FAILURE, KIND_FINISH, KIND_START, KIND_TEXT,
    KIND_TOOL_CALL, KIND_USAGE, LlmAdapter, LlmEvent,
)


class AnthropicAdapter(LlmAdapter):
    name = "anthropic"

    def __init__(
        self,
        api_key: str | None = None,
        model: str = "claude-sonnet-4-6",
        base_url: str | None = None,
        auth_token: str | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = model
        self.base_url = base_url or os.environ.get("ANTHROPIC_BASE_URL", "")
        self.auth_token = auth_token or os.environ.get("ANTHROPIC_AUTH_TOKEN", "")

    def stream(self, messages: list[dict[str, Any]], **params: Any) -> Iterator[LlmEvent]:
        try:
            import anthropic

            client_kwargs: dict[str, Any] = {"api_key": self.api_key}
            if self.base_url:
                client_kwargs["base_url"] = self.base_url
            if self.auth_token:
                client_kwargs["auth_token"] = self.auth_token

            client = anthropic.Anthropic(**client_kwargs)

            system_parts: list[str] = []
            api_messages: list[dict[str, Any]] = []
            for msg in messages:
                if msg.get("role") == "system":
                    system_parts.append(str(msg.get("content", "")))
                else:
                    api_messages.append(msg)

            kwargs: dict[str, Any] = {
                "model": params.get("model", self.model),
                "max_tokens": params.get("max_tokens", 4096),
                "messages": api_messages,
            }
            if system_parts:
                kwargs["system"] = "\n\n".join(system_parts)
            if "tools" in params:
                kwargs["tools"] = params["tools"]

            yield LlmEvent(KIND_START, {"id": "anthropic-1", "provider": self.name})

            with client.messages.stream(**kwargs) as stream:
                text_buffer: list[str] = []
                for event in stream:
                    if event.type == "content_block_delta":
                        delta = event.delta
                        if delta.type == "text_delta":
                            text_buffer.append(delta.text)
                            yield LlmEvent(KIND_TEXT, delta.text)

                final_message = stream.get_final_message()
                for block in final_message.content:
                    if block.type == "tool_use":
                        yield LlmEvent(KIND_TOOL_CALL, {
                            "id": block.id, "tool": block.name,
                            "args": json.dumps(block.input) if isinstance(block.input, dict) else str(block.input),
                        })

                usage = final_message.usage
                yield LlmEvent(KIND_USAGE, {
                    "prompt_tokens": usage.input_tokens,
                    "completion_tokens": usage.output_tokens,
                })
                yield LlmEvent(KIND_FINISH, {"stop_reason": final_message.stop_reason})
        except Exception as exc:
            yield LlmEvent(KIND_FAILURE, {"error": str(exc), "type": type(exc).__name__})


class AnthropicProvider:
    inject = ["llm"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if cfg.get("disabled", False):
            return lambda: None
        adapter = AnthropicAdapter(
            api_key=cfg.get("api_key"),
            model=cfg.get("model", "claude-sonnet-4-6"),
            base_url=cfg.get("base_url"),
            auth_token=cfg.get("auth_token"),
        )
        return ctx.llm.register("anthropic", adapter)


component = AnthropicProvider()