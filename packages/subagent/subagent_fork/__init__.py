"""Fork subagent provider: creates an agent that inherits the parent's
conversation context (messages + system prompt).

Registers as the ``"fork"`` provider in the SubagentRegistry. Unlike
spawn, a fork continues the conversation from the parent's full message
history, so it has context of everything that happened before the fork.
"""

from __future__ import annotations

from typing import Any


class ForkProvider:
    """Creates and runs forked sub-agents with inherited conversation context.

    inject = ["subagents", "agent_loop", "session", "agent_models", "tools", "llm", "hooks"]
    """

    inject = ["subagents", "agent_loop", "session", "agent_models", "tools", "llm", "hooks"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        def fork_spawner(prompt: str, agent_config: dict[str, Any] | None = None) -> dict[str, Any]:
            """Create and run a forked sub-agent that inherits the parent's context.

            Args:
                prompt: The task prompt for the sub-agent.
                agent_config: Optional overrides:
                    - parent_messages: List of messages to inherit from parent
                    - parent_system_prompt: System prompt to inherit from parent
                    - max_turns: Max turns override
            """
            ac = agent_config or {}
            if not isinstance(ac, dict):
                return {"ok": False, "error": f"agent_config must be a dict, got {type(ac).__name__}"}

            # Get the fork definition
            definition = ctx.agent_models.get("fork")
            if definition is None:
                return {
                    "ok": False,
                    "error": "fork agent definition not registered",
                }

            # Create fresh session for the fork
            sub_session = ctx.session.create()

            # Build system prompt from parent
            parent_system_prompt = ac.get("parent_system_prompt", "")
            fork_system = definition.get_system_prompt()
            if parent_system_prompt:
                system_prompt = parent_system_prompt
            else:
                system_prompt = fork_system

            # Determine max turns
            max_turns = ac.get("max_turns") or definition.max_turns or 200

            # Create agent
            agent = ctx.agent_loop.create_agent(
                llm=ctx.llm.active,
                tools=ctx.tools,
                session=sub_session,
                hooks=ctx.hooks,
                max_steps=max_turns,
            )

            if system_prompt:
                agent._system_prompt = system_prompt

            # Copy parent messages into the fork
            parent_messages = ac.get("parent_messages", [])
            agent._messages = list(parent_messages)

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
                "agent_type": "fork",
                "response": response_text.strip(),
                "reason": reason,
                "turns": len([
                    e for e in sub_session.events() if e.type == "turn/end"
                ]),
                "tool_results": tool_results,
            }

        return ctx.subagents.register("fork", fork_spawner)


component = ForkProvider()