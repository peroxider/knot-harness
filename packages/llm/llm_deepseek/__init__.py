"""Provider: DeepSeek LLM adapter.

Implements LlmAdapter for the DeepSeek API (OpenAI-compatible endpoint).
"""

from __future__ import annotations

import json
import os
from typing import Any, Iterator

from knot_harness.packages.llm.llm.adapter import (
    KIND_FAILURE, KIND_FINISH, KIND_START, KIND_TEXT,
    KIND_TOOL_CALL, KIND_USAGE, LlmAdapter, LlmEvent,
)


class DeepSeekAdapter(LlmAdapter):
    name = "deepseek"

    def __init__(self, api_key: str | None = None, base_url: str | None = None,
                 model: str = "deepseek-chat") -> None:
        self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY", "")
        self.base_url = base_url or "https://api.deepseek.com/v1"
        self.model = model

    def stream(self, messages: list[dict[str, Any]], **params: Any) -> Iterator[LlmEvent]:
        import requests

        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": params.get("model", self.model),
            "messages": messages,
            "stream": True,
        }
        for key in ("max_tokens", "temperature"):
            if key in params:
                body[key] = params[key]

        try:
            response = requests.post(url, headers=headers, json=body, stream=True, timeout=300)
            response.raise_for_status()
            yield LlmEvent(KIND_START, {"id": "deepseek-1", "provider": self.name})
            text_buffer: list[str] = []
            tool_calls: list[dict[str, Any]] = []

            for line in response.iter_lines(decode_unicode=True):
                if not line or not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except json.JSONDecodeError:
                    continue
                for choice in chunk.get("choices", []):
                    delta = choice.get("delta", {})
                    content = delta.get("content")
                    if content:
                        text_buffer.append(content)
                        yield LlmEvent(KIND_TEXT, content)
                    for tc in delta.get("tool_calls") or []:
                        idx = tc.get("index", 0)
                        while len(tool_calls) <= idx:
                            tool_calls.append({"id": "", "tool": "", "args": ""})
                        if "id" in tc:
                            tool_calls[idx]["id"] = tc["id"]
                        if "function" in tc:
                            if "name" in tc["function"]:
                                tool_calls[idx]["tool"] = tc["function"]["name"]
                            if "arguments" in tc["function"]:
                                tool_calls[idx]["args"] += tc["function"]["arguments"]
                    if choice.get("finish_reason") == "tool_calls":
                        for tc in tool_calls:
                            yield LlmEvent(KIND_TOOL_CALL, {"id": tc["id"], "tool": tc["tool"], "args": tc["args"]})

            prompt_tokens = len(str(messages)) // 4
            completion_tokens = len("".join(text_buffer)) // 4
            yield LlmEvent(KIND_USAGE, {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens})
            yield LlmEvent(KIND_FINISH, {"stop_reason": "stop"})
        except Exception as exc:
            yield LlmEvent(KIND_FAILURE, {"error": str(exc), "type": type(exc).__name__})


class DeepSeekProvider:
    inject = ["llm"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        adapter = DeepSeekAdapter(
            api_key=cfg.get("api_key"),
            base_url=cfg.get("base_url"),
            model=cfg.get("model", "deepseek-chat"),
        )
        return ctx.llm.register("deepseek", adapter)


component = DeepSeekProvider()