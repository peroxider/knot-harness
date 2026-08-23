"""Gemini provider stub — wraps google-genai for chat completions."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class GeminiProvider:
    """Minimal Gemini chat provider.

    Full message format conversion (Anthropic <-> Gemini contents/parts)
    is delegated to the google-genai SDK.
    """

    def __init__(self, api_key: str | None = None, model: str = "gemini-2.5-flash"):
        import os
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key)

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> dict[str, Any]:
        """Send a chat completion request to Gemini."""
        if not self.api_key:
            raise RuntimeError("Gemini API key not configured")
        try:
            from google import genai
            client = genai.Client(api_key=self.api_key)
            model = kwargs.get("model", self.model)
            # Convert messages to Gemini format
            contents = self._to_gemini_contents(messages)
            response = client.models.generate_content(
                model=model,
                contents=contents,
            )
            return {"content": response.text, "model": model}
        except Exception as exc:
            logger.error("Gemini chat failed: %s", exc)
            raise

    def _to_gemini_contents(self, messages: list[dict[str, Any]]) -> list[Any]:
        """Convert chat messages to Gemini content format."""
        contents = []
        for msg in messages:
            role = "user" if msg.get("role") == "user" else "model"
            text = msg.get("content", "")
            if isinstance(text, str):
                contents.append({"role": role, "parts": [{"text": text}]})
            elif isinstance(text, list):
                parts = []
                for block in text:
                    if isinstance(block, dict):
                        if block.get("type") == "text":
                            parts.append({"text": block.get("text", "")})
                        elif block.get("type") == "image":
                            parts.append({
                                "inline_data": {
                                    "mime_type": block.get("mime_type", "image/png"),
                                    "data": block.get("data", ""),
                                }
                            })
                contents.append({"role": role, "parts": parts or [{"text": ""}]})
        return contents
