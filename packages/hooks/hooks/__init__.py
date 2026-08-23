"""Host hook registry: cordis HookRegistry with agent-specific hookspecs.

Extends python-cordis HookRegistry with agent lifecycle hookspecs:
agent_pre_llm, agent_post_llm, agent_pre_tool, agent_post_tool,
agent_turn_end. Registered as ``ctx.hooks`` on the Host plane.
"""

from __future__ import annotations

import sys
from typing import Any

from python_cordis.core.hook import HookRegistry, hookspec


# ── Agent lifecycle hookspecs ──

@hookspec
def agent_pre_llm(messages: list[dict[str, Any]], system_prompt: str, next: Any) -> Any:
    """Rewrite messages/system_prompt before the LLM call. Delegate via next()."""


@hookspec
def agent_post_llm(assistant_messages: list[dict[str, Any]], tool_use_blocks: list[dict[str, Any]], next: Any) -> Any:
    """Observe/rewrite assistant response after LLM. Delegate via next()."""


@hookspec
def agent_pre_tool(tool_use_blocks: list[dict[str, Any]], next: Any) -> Any:
    """Intercept tool calls before execution. Delegate via next()."""


@hookspec
def agent_post_tool(tool_results: list[dict[str, Any]], next: Any) -> Any:
    """Process tool results after execution. Delegate via next()."""


@hookspec
def agent_turn_end(reason: str, next: Any) -> Any:
    """Fires at the end of each agent turn. Delegate via next()."""


@hookspec
def agent_request_error(error: Exception, request: dict[str, Any], next: Any) -> Any:
    """Handle LLM request errors (max_output_tokens, prompt_too_long, etc.)."""


@hookspec
def llm_event(event: Any, next: Any) -> Any:
    """Streaming LLM event callback. Delegate via next()."""


class HookRegistryService:
    """Host-plane hook registry with agent lifecycle specs.

    inject = []
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        hooks = HookRegistry()
        hooks.add_spec(sys.modules[__name__])
        dispose = ctx.parent.register("hooks", hooks)
        ctx.effect(dispose)
        return dispose


component = HookRegistryService()