"""LLM adapter interface — formerly python_cordis.seams.llm."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections import namedtuple
from typing import Any, Iterator

# Event kinds
KIND_START = "start"
KIND_TEXT = "text"
KIND_TOOL_CALL = "tool_call"
KIND_USAGE = "usage"
KIND_FINISH = "finish"
KIND_FAILURE = "failure"

LlmEvent = namedtuple("LlmEvent", ["kind", "data"])


class LlmAdapter(ABC):
    """Abstract base for LLM provider adapters."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Provider name (e.g. 'anthropic', 'openai')."""
        ...

    @abstractmethod
    def stream(self, messages: list[dict[str, Any]], **params: Any) -> Iterator[LlmEvent]:
        """Stream LLM responses as LlmEvent items."""
        ...
