"""Agent compaction: context compression pipeline.

Implements compaction strategies that run before each LLM call via the
agent_pre_llm hook. Strategies are applied in order: truncate tool results,
snip oldest turns, then check if autocompact is needed.
"""

from __future__ import annotations

from typing import Any


def _estimate_tokens(text: str) -> int:
    """Rough token estimation: ~4 characters per token."""
    return max(1, len(text) // 4)


def _message_tokens(msg: dict[str, Any]) -> int:
    """Estimate tokens in a single message."""
    content = msg.get("content", "")
    if isinstance(content, str):
        return _estimate_tokens(content)
    if isinstance(content, list):
        total = 0
        for block in content:
            if isinstance(block, dict):
                text = block.get("text", "") or str(block.get("content", ""))
                total += _estimate_tokens(text)
            else:
                total += _estimate_tokens(str(block))
        return total
    return _estimate_tokens(str(content))


def _total_tokens(messages: list[dict[str, Any]]) -> int:
    return sum(_message_tokens(m) for m in messages)


def _is_tool_result(msg: dict[str, Any]) -> bool:
    """Check if a user message is actually a tool result."""
    content = msg.get("content", "")
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                return True
    return msg.get("role") == "tool"


class CompactionStrategy:
    """Base class for a compaction strategy."""

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        return messages


class ToolResultBudget(CompactionStrategy):
    """Truncate tool result content exceeding a byte budget."""

    def __init__(self, max_bytes: int = 10000) -> None:
        self.max_bytes = max_bytes

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        text = str(block.get("content", ""))
                        if len(text) > self.max_bytes:
                            block["content"] = text[:self.max_bytes] + "\n... [truncated]"
        return messages


class SnipStrategy(CompactionStrategy):
    """Remove oldest user/assistant turn pairs to stay within token budget."""

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        if _total_tokens(messages) <= token_budget:
            return messages

        result = list(messages)

        while _total_tokens(result) > token_budget and len(result) > 2:
            first_user = None
            for i, msg in enumerate(result):
                if msg.get("role") == "user" and not _is_tool_result(msg):
                    first_user = i
                    break

            if first_user is None or first_user >= len(result) - 1:
                break

            next_asst = None
            for i in range(first_user + 1, len(result)):
                if result[i].get("role") == "assistant":
                    next_asst = i
                    break

            if next_asst is None:
                del result[first_user]
                continue

            del result[next_asst]
            del result[first_user]

        return result


class MicrocompactStrategy(CompactionStrategy):
    """Summarize individual messages in-place. Requires LLM — stub for now."""

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        return messages


class CollapseStrategy(CompactionStrategy):
    """Collapse multiple messages into a single summary. Requires LLM — stub for now."""

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        return messages


class AutocompactStrategy(CompactionStrategy):
    """Check if total tokens exceed threshold * budget and snipping is needed."""

    def __init__(self, threshold: float = 0.9) -> None:
        self.threshold = threshold

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        current = _total_tokens(messages)
        limit = int(token_budget * self.threshold)
        if current > limit:
            return SnipStrategy().run(messages, limit)
        return messages


class CompactionPipeline:
    """Ordered chain of compaction strategies."""

    def __init__(self, strategies: list[CompactionStrategy] | None = None) -> None:
        self._strategies = strategies or []

    def run(self, messages: list[dict[str, Any]], token_budget: int) -> list[dict[str, Any]]:
        result = list(messages)
        for strategy in self._strategies:
            result = strategy.run(result, token_budget)
        return result


class CompactionComponent:
    """Compaction pipeline component, plugs into agent_pre_llm hook.

    inject = ["session", "hooks", "parent"]
    """

    inject = ["session", "hooks", "parent"]

    def __init__(self) -> None:
        self._pipeline = CompactionPipeline()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        strategies: list[CompactionStrategy] = [
            ToolResultBudget(cfg.get("toolResultBudget", 10000)),
            AutocompactStrategy(cfg.get("autocompactThreshold", 0.9)),
        ]
        self._pipeline = CompactionPipeline(strategies)

        def on_pre_llm(messages: list[dict[str, Any]], system_prompt: str, next: Any) -> Any:
            budget = cfg.get("tokenBudget", 100000)
            compacted = self._pipeline.run(messages, budget)
            messages.clear()
            messages.extend(compacted)
            return next()

        dispose_hook = ctx.on(ctx.hooks, "agent_pre_llm", on_pre_llm)
        dispose_register = ctx.parent.register("compaction", self)
        ctx.effect(dispose_register)

        def dispose() -> None:
            dispose_hook()
            dispose_register()

        return dispose


component = CompactionComponent()