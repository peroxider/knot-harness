"""Provider: OpenAI LLM adapter.

Implements LlmAdapter for the OpenAI Chat Completions API.
"""

from __future__ import annotations

import os
from typing import Any, Iterator

from knot_harness.packages.llm.llm.adapter import (
    KIND_FAILURE, KIND_FINISH, KIND_START, KIND_TEXT,
    KIND_TOOL_CALL, KIND_USAGE, LlmAdapter, LlmEvent,
)


class OpenAIAdapter(LlmAdapter):
    name = "openai"

    def __init__(self, api_key: str | None = None, model: str = "gpt-4o") -> None:
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.model = model

    def stream(self, messages: list[dict[str, Any]], **params: Any) -> Iterator[LlmEvent]:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=self.api_key)
            kwargs: dict[str, Any] = {
                "model": params.get("model", self.model),
                "messages": messages,
                "stream": True,
            }
            if "max_tokens" in params:
                kwargs["max_tokens"] = params["max_tokens"]

            yield LlmEvent(KIND_START, {"id": "openai-1", "provider": self.name})
            stream = client.chat.completions.create(**kwargs)
            text_buffer: list[str] = []
            tool_calls: list[dict[str, Any]] = []

            for chunk in stream:
                choices = chunk.choices
                if not choices:
                    continue
                delta = choices[0].delta
                if delta.content:
                    text_buffer.append(delta.content)
                    yield LlmEvent(KIND_TEXT, delta.content)
                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        idx = tc.index
                        while len(tool_calls) <= idx:
                            tool_calls.append({"id": "", "tool": "", "args": ""})
                        if tc.id:
                            tool_calls[idx]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls[idx]["tool"] = tc.function.name
                            if tc.function.arguments:
                                tool_calls[idx]["args"] += tc.function.arguments
                if choices[0].finish_reason == "tool_calls":
                    for tc in tool_calls:
                        yield LlmEvent(KIND_TOOL_CALL, {"id": tc["id"], "tool": tc["tool"], "args": tc["args"]})

            prompt_tokens = len(str(messages)) // 4
            completion_tokens = len("".join(text_buffer)) // 4
            yield LlmEvent(KIND_USAGE, {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens})
            yield LlmEvent(KIND_FINISH, {"stop_reason": "stop"})
        except Exception as exc:
            yield LlmEvent(KIND_FAILURE, {"error": str(exc), "type": type(exc).__name__})


class OpenAIProvider:
    inject = ["llm"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        if cfg.get("disabled", False):
            return lambda: None
        adapter = OpenAIAdapter(
            api_key=cfg.get("api_key"),
            model=cfg.get("model", "gpt-4o"),
        )
        return ctx.llm.register("openai", adapter)


component = OpenAIProvider()