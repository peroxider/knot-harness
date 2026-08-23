"""Prompt-to-subagent-type classifier.

When the Agent tool is invoked without an explicit ``subagent_type``,
this module decides whether the user's prompt semantically points at
the Explore or Plan one-shot agents, or should fall through to
``general-purpose``.

The classifier is a pure function — no I/O, no LLM call, no
side-effects. It runs on every Agent-tool invocation, so it must be
fast (sub-millisecond) and deterministic.

Registered as ``ctx.agent_routing`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Final, Iterable

GENERAL_PURPOSE_FALLBACK: Final[str] = "general-purpose"

# Substrings (case-insensitive) that signal an Explore intent.
_EXPLORE_PHRASES: Final[tuple[str, ...]] = (
    "explore the codebase",
    "look around",
    "find files",
    "find all",
    "what files",
    "where is",
    "where are",
    "search for",
    "grep for",
    "scan the",
    "list the files",
    "show me the files",
    "understand the structure",
    "how is the code organized",
    "what modules",
    "trace through",
    "walk me through",
    "summarize the",
    "overview of",
    "what does this project",
)

# Substrings that signal a Plan intent.
_PLAN_PHRASES: Final[tuple[str, ...]] = (
    "make a plan",
    "create a plan",
    "draft a plan",
    "build a plan",
    "plan out",
    "plan the",
    "design the",
    "design a",
    "come up with a plan",
    "propose a plan",
    "outline the steps",
    "outline how",
    "step by step",
    "what's the best approach",
    "how should we approach",
    "what would it take to",
    "how would you implement",
    "architect a",
    "architect the",
    "implementation plan",
)


def _score(prompt_lower: str, phrases: tuple[str, ...]) -> int:
    """Count how many distinct phrases appear in the prompt."""
    return sum(1 for p in phrases if p in prompt_lower)


def classify_prompt_to_subagent_type(
    prompt: str,
    available: Iterable[str],
) -> str:
    """Return the best ``subagent_type`` for ``prompt``.

    Decision rules:
    1. Empty/whitespace-only prompt → fallback.
    2. Higher phrase-table score wins.
    3. Tie (both > 0, equal) → Plan.
    4. Both zero → fallback.
    5. Winner must be in ``available``; otherwise fallback.
    """
    if not prompt or not prompt.strip():
        return GENERAL_PURPOSE_FALLBACK

    prompt_lower = prompt.lower()
    explore_score = _score(prompt_lower, _EXPLORE_PHRASES)
    plan_score = _score(prompt_lower, _PLAN_PHRASES)

    if explore_score == 0 and plan_score == 0:
        return GENERAL_PURPOSE_FALLBACK

    if plan_score >= explore_score:
        winner = "Plan"
    else:
        winner = "Explore"

    if winner not in set(available):
        return GENERAL_PURPOSE_FALLBACK
    return winner


class AgentRoutingService:
    """Agent-plane prompt routing service.

    Provides a classifier that maps user prompts to subagent types
    when no explicit ``subagent_type`` is given.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: object, config: dict | None = None) -> object:
        service = {
            "classify": classify_prompt_to_subagent_type,
            "GENERAL_PURPOSE_FALLBACK": GENERAL_PURPOSE_FALLBACK,
        }
        dispose = ctx.parent.register("agent_routing", service)
        return dispose


component = AgentRoutingService()