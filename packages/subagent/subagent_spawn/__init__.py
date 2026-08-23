"""Spawn subagent provider: creates a fresh, isolated agent with its own
session and conversation history.

Registers as the ``"spawn"`` provider in the SubagentRegistry. When the
``subagent`` tool is called, this provider creates a new Agent based on
the requested ``subagent_type`` (resolved from the AgentModelRegistry),
applies tool restrictions, and runs the agent to completion.
"""

from __future__ import annotations

from typing import Any


class SpawnProvider:
    """Creates and runs isolated sub-agents.

    inject = ["subagents", "agent_loop", "session", "agent_models", "tools", "llm", "hooks"]
    """

    inject = ["subagents", "agent_loop", "session", "agent_models", "tools", "llm", "hooks"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        def spawner(prompt: str, agent_config: dict[str, Any] | None = None) -> dict[str, Any]:
            """Create and run a fresh sub-agent for a delegated task.

            Args:
                prompt: The task prompt for the sub-agent.
                agent_config: Optional overrides:
                    - subagent_type: Agent type to spawn (default: "general-purpose")
                    - model: Model override
                    - max_turns: Max turns override
                    - permission_mode: Permission mode override
            """
            ac = agent_config or {}
            if not isinstance(ac, dict):
                return {"ok": False, "error": f"agent_config must be a dict, got {type(ac).__name__}"}
            agent_type = ac.get("subagent_type", "general-purpose")

            # Resolve agent definition
            definition = ctx.agent_models.get(agent_type)
            if definition is None:
                return {
                    "ok": False,
                    "error": f"unknown agent type: {agent_type!r}",
                }

            # Determine model
            model = ac.get("model") or definition.model
            provider = ac.get("provider") or definition.provider

            # Build restricted tool set
            if definition.tools and definition.tools != ["*"]:
                allowed = set(definition.tools)
                subagent_tools = _RestrictedToolRegistry(ctx.tools, allowed)
            elif definition.disallowed_tools:
                subagent_tools = _RestrictedToolRegistry(
                    ctx.tools, disallowed=set(definition.disallowed_tools)
                )
            else:
                subagent_tools = ctx.tools

            # Create fresh session
            sub_session = ctx.session.create()

            # Resolve LLM adapter
            adapter = ctx.llm.active
            if model and model != "inherit" and hasattr(adapter, "model"):
                adapter.model = model

            # Build system prompt
            system_prompt = definition.get_system_prompt(
                description=ac.get("description", ""),
                prompt=prompt,
            )

            # Create agent
            max_turns = ac.get("max_turns") or definition.max_turns or 30
            agent = ctx.agent_loop.create_agent(
                llm=adapter,
                tools=subagent_tools,
                session=sub_session,
                hooks=ctx.hooks,
                max_steps=max_turns,
            )

            if system_prompt:
                agent._system_prompt = system_prompt

            # Run
            agent.send({"role": "user", "content": prompt})
            reason = agent.run()

            # Collect result
            response_text = ""
            tool_results: list[dict[str, Any]] = []
            for msg in agent._messages:
                if msg.get("role") == "assistant":
                    content = msg.get("content", "")
                    if isinstance(content, str):
                        response_text = content
                    elif isinstance(content, list):
                        for block in content:
                            if isinstance(block, dict) and block.get("type") == "text":
                                response_text += block.get("text", "")
                elif msg.get("role") == "user" and isinstance(msg.get("content"), list):
                    for block in msg["content"]:
                        if isinstance(block, dict) and block.get("type") == "tool_result":
                            tool_results.append({
                                "tool_use_id": block.get("tool_use_id", ""),
                                "content": str(block.get("content", ""))[:500],
                            })

            return {
                "ok": True,
                "agent_type": agent_type,
                "response": response_text.strip(),
                "reason": reason,
                "turns": len([
                    e for e in sub_session.events() if e.type == "turn/end"
                ]),
                "tool_results": tool_results,
            }

        return ctx.subagents.register("spawn", spawner)


class _RestrictedToolRegistry:
    """Wraps a ToolRegistry to restrict which tools are available."""

    def __init__(
        self,
        parent: Any,
        allowed: set[str] | None = None,
        disallowed: set[str] | None = None,
    ) -> None:
        self._parent = parent
        self._allowed = allowed
        self._disallowed = disallowed or set()

    def get(self, name: str) -> Any:
        if self._allowed is not None and name not in self._allowed:
            return None
        if name in self._disallowed:
            return None
        return self._parent.get(name)

    def list(self) -> list[str]:
        all_tools = self._parent.list()
        if self._allowed is not None:
            return [t for t in all_tools if t in self._allowed]
        return [t for t in all_tools if t not in self._disallowed]

    def __contains__(self, name: str) -> bool:
        return self.get(name) is not None

    @property
    def _tools(self) -> dict[str, Any]:
        return {name: self.get(name) for name in self.list() if self.get(name) is not None}


component = SpawnProvider()