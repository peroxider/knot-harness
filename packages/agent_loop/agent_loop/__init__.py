"""Host agent loop: drives the turn/step conversation loop.

Adapts python-cordis Agent loop with compaction, token budgeting, and
hook-mediated extension points. Registered as ``ctx.agent_loop``.
"""

from __future__ import annotations

from typing import Any

from knot_harness.packages.agent.core import Agent, Inbox, NEXT_STEP
from knot_harness.packages.agent.core import Agent
from knot_harness.packages.llm.llm.adapter import LlmAdapter
from knot_harness.packages.tools.tools.pipeline import ToolRegistry
from knot_harness.packages.session.session.types import Session


class AgentLoopService:
    """Host-plane agent loop factory.

    Creates and drives Agent instances per session. Plugs into the hook
    system for pre/post LLM, pre/post tool, and turn-end extension points.

    inject = ["llm", "tools", "session", "hooks", "parent"]
    """

    inject = ["llm", "tools", "session", "hooks", "parent"]

    def __init__(self) -> None:
        self._max_steps = 30

    def create_agent(
        self,
        llm: LlmAdapter,
        tools: ToolRegistry,
        session: Session,
        hooks: Any,
        max_steps: int | None = None,
        name: str = "knot",
    ) -> Agent:
        return Agent(
            llm=llm,
            tools=tools,
            session=session,
            hooks=hooks,
            max_steps=max_steps or self._max_steps,
            name=name,
        )

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._max_steps = cfg.get("max_steps", 30)
        dispose = ctx.parent.register("agent_loop", self)
        ctx.effect(dispose)
        return dispose


component = AgentLoopService()