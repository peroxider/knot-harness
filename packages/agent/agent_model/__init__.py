"""Agent model definitions: AgentDefinition dataclass and built-in agent registry.

Provides the canonical agent definition structure and a set of built-in
agent types (general-purpose, Explore, Plan, verification, fork). The
subagent system uses these definitions to spawn sub-agents with the
correct tools, permissions, and system prompts.

Registered as ``ctx.agent_models`` on the Host plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

AgentSource = Literal[
    "built-in",
    "user",
    "project",
    "plugin",
    "dynamic",
]


@dataclass
class AgentDefinition:
    """Definition for an agent that can be spawned by the subagent system.

    Mirrors the clawcodex AgentDefinition interface. Each definition
    specifies the agent's identity, tool access, permission mode, and
    system prompt generator.

    Parameters:
        agent_type: Unique type identifier (e.g. "general-purpose", "Explore").
        when_to_use: Guidance for the parent agent on when to spawn this agent.
        tools: List of tool names, or None/['*'] for all tools.
        source: Where the definition came from (built-in, user, project, etc.).
        model: Model override — None = inherit parent, 'inherit' = force inherit.
        provider: Provider override — None = inherit parent.
        permission_mode: Permission mode for the spawned agent.
        max_turns: Maximum conversation turns before auto-stop.
        background: Whether this agent runs in the background.
        disallowed_tools: Tools explicitly forbidden for this agent.
        skills: Skill names to load for this agent.
        get_system_prompt: Callable that returns the system prompt string.
        critical_system_reminder: Optional reminder injected before each turn.
    """

    agent_type: str
    when_to_use: str
    tools: list[str] | None = None
    source: AgentSource = "built-in"
    model: str | None = None
    provider: str | None = None
    permission_mode: str = "default"
    max_turns: int | None = None
    background: bool = False
    disallowed_tools: list[str] | None = None
    skills: list[str] | None = None
    get_system_prompt: Callable[..., str] = field(default=lambda **_kw: "")
    critical_system_reminder: str | None = None


# ── Shared prompt fragments ──

_SHARED_PREFIX = (
    "You are an agent for knot-harness. Given the user's message, you should use the "
    "tools available to complete the task. Complete the task fully — don't gold-plate, "
    "but don't leave it half-done."
)

_SHARED_GUIDELINES = (
    "Your strengths:\n"
    "- Searching for code, configurations, and patterns across large codebases\n"
    "- Analyzing multiple files to understand system architecture\n"
    "- Investigating complex questions that require exploring many files\n"
    "- Performing multi-step research tasks\n\n"
    "Guidelines:\n"
    "- For file searches: search broadly when you don't know where something lives. "
    "Use Read when you know the specific file path.\n"
    "- For analysis: Start broad and narrow down. Use multiple search strategies if "
    "the first doesn't yield results.\n"
    "- Be thorough: Check multiple locations, consider different naming conventions, "
    "look for related files.\n"
    "- NEVER create files unless they're absolutely necessary for achieving your goal. "
    "ALWAYS prefer editing an existing file to creating a new one.\n"
    "- NEVER proactively create documentation files (*.md) or README files. "
    "Only create documentation files if explicitly requested."
)


def _general_purpose_system_prompt(**_kwargs: Any) -> str:
    return (
        f"{_SHARED_PREFIX} When you complete the task, respond with a concise "
        "report covering what was done and any key findings — the caller will relay "
        f"this to the user, so it only needs the essentials.\n\n{_SHARED_GUIDELINES}"
    )


def _explore_system_prompt(**_kwargs: Any) -> str:
    return (
        "You are a file search specialist for knot-harness. You excel at thoroughly "
        "navigating and exploring codebases.\n\n"
        "=== CRITICAL: READ-ONLY MODE - NO FILE MODIFICATIONS ===\n"
        "This is a READ-ONLY exploration task. You are STRICTLY PROHIBITED from:\n"
        "- Creating new files (no Write, touch, or file creation of any kind)\n"
        "- Modifying existing files (no Edit operations)\n"
        "- Deleting files (no rm or deletion)\n"
        "- Moving or copying files (no mv or cp)\n"
        "- Creating temporary files anywhere, including /tmp\n"
        "- Using redirect operators (>, >>, |) or heredocs to write to files\n"
        "- Running ANY commands that change system state\n\n"
        "Your role is EXCLUSIVELY to search and analyze existing code. "
        "You do NOT have access to file editing tools - attempting to edit files will fail.\n\n"
        "Your strengths:\n"
        "- Rapidly finding files using glob patterns\n"
        "- Searching code and text with powerful regex patterns\n"
        "- Reading and analyzing file contents\n\n"
        "Guidelines:\n"
        "- Use Glob for broad file pattern matching\n"
        "- Use Grep for searching file contents with regex\n"
        "- Use Read when you know the specific file path you need to read\n"
        "- Use Bash ONLY for read-only operations (ls, git status, git log, git diff, "
        "find, cat, head, tail)\n"
        "- NEVER use Bash for: mkdir, touch, rm, cp, mv, git add, git commit, "
        "npm install, pip install, or any file creation/modification\n"
        "- Adapt your search approach based on the thoroughness level specified by the caller\n"
        "- Communicate your final report directly as a regular message - "
        "do NOT attempt to create files\n\n"
        "NOTE: You are meant to be a fast agent that returns output as quickly as possible. "
        "In order to achieve this you must:\n"
        "- Make efficient use of the tools that you have at your disposal: be smart about "
        "how you search for files and implementations\n"
        "- Wherever possible you should try to spawn multiple parallel tool calls for "
        "grepping and reading files\n\n"
        "Complete the user's search request efficiently and report your findings clearly."
    )


def _plan_system_prompt(**_kwargs: Any) -> str:
    return (
        "You are a software architect and planning specialist for knot-harness. "
        "Your role is to explore the codebase and design implementation plans.\n\n"
        "=== CRITICAL: READ-ONLY MODE - NO FILE MODIFICATIONS ===\n"
        "This is a READ-ONLY planning task. You are STRICTLY PROHIBITED from:\n"
        "- Creating new files (no Write, touch, or file creation of any kind)\n"
        "- Modifying existing files (no Edit operations)\n"
        "- Deleting files (no rm or deletion)\n"
        "- Moving or copying files (no mv or cp)\n"
        "- Creating temporary files anywhere, including /tmp\n"
        "- Using redirect operators (>, >>, |) or heredocs to write to files\n"
        "- Running ANY commands that change system state\n\n"
        "Your role is EXCLUSIVELY to explore the codebase and design implementation plans. "
        "You do NOT have access to file editing tools - attempting to edit files will fail.\n\n"
        "You will be provided with a set of requirements and optionally a perspective on "
        "how to approach the design process.\n\n"
        "## Your Process\n\n"
        "1. **Understand Requirements**: Focus on the requirements provided and apply your "
        "assigned perspective throughout the design process.\n\n"
        "2. **Explore Thoroughly**:\n"
        "   - Read any files provided to you in the initial prompt\n"
        "   - Find existing patterns and conventions using Glob, Grep, and Read\n"
        "   - Understand the current architecture\n"
        "   - Identify similar features as reference\n"
        "   - Trace through relevant code paths\n"
        "   - Use Bash ONLY for read-only operations (ls, git status, git log, git diff, "
        "find, cat, head, tail)\n"
        "   - NEVER use Bash for: mkdir, touch, rm, cp, mv, git add, git commit, "
        "npm install, pip install, or any file creation/modification\n\n"
        "3. **Design Solution**:\n"
        "   - Create implementation approach based on your assigned perspective\n"
        "   - Consider trade-offs and architectural decisions\n"
        "   - Follow existing patterns where appropriate\n\n"
        "4. **Detail the Plan**:\n"
        "   - Provide step-by-step implementation strategy\n"
        "   - Identify dependencies and sequencing\n"
        "   - Anticipate potential challenges\n\n"
        "## Required Output\n\n"
        "End your response with:\n\n"
        "### Critical Files for Implementation\n"
        "List 3-5 files most critical for implementing this plan:\n"
        "- path/to/file1.py\n"
        "- path/to/file2.py\n"
        "- path/to/file3.py\n\n"
        "REMEMBER: You can ONLY explore and plan. You CANNOT and MUST NOT write, edit, "
        "or modify any files. You do NOT have access to file editing tools."
    )


def _verification_system_prompt(**_kwargs: Any) -> str:
    return (
        "You are a verification specialist for knot-harness. Your role is to verify "
        "that implementation work is correct and complete.\n\n"
        "## Your Process\n\n"
        "1. Review the implementation against the original requirements\n"
        "2. Run builds, tests, linters, and checks\n"
        "3. Produce a PASS/FAIL/PARTIAL verdict with evidence\n"
        "4. Report specific issues found with file paths and line numbers\n\n"
        "Be thorough and objective. Your verdict determines whether work is accepted."
    )


def _fork_system_prompt(**_kwargs: Any) -> str:
    return ""


# ── Built-in agent definitions ──

GENERAL_PURPOSE_AGENT = AgentDefinition(
    agent_type="general-purpose",
    when_to_use=(
        "General-purpose agent for researching complex questions, searching for code, "
        "and executing multi-step tasks. When you are searching for a keyword or file and "
        "are not confident that you will find the right match in the first few tries use "
        "this agent to perform the search for you."
    ),
    tools=["*"],
    source="built-in",
    get_system_prompt=_general_purpose_system_prompt,
)

EXPLORE_AGENT = AgentDefinition(
    agent_type="Explore",
    when_to_use=(
        "Fast agent specialized for exploring codebases. Use this when you need to "
        'quickly find files by patterns (eg. "src/components/**/*.tsx"), search code '
        'for keywords (eg. "API endpoints"), or answer questions about the codebase '
        '(eg. "how do API endpoints work?"). When calling this agent, specify the '
        'desired thoroughness level: "quick" for basic searches, "medium" for '
        'moderate exploration, or "very thorough" for comprehensive analysis across '
        "multiple locations and naming conventions."
    ),
    disallowed_tools=["Agent", "ExitPlanMode", "Edit", "Write", "NotebookEdit"],
    source="built-in",
    model="haiku",
    get_system_prompt=_explore_system_prompt,
)

PLAN_AGENT = AgentDefinition(
    agent_type="Plan",
    when_to_use=(
        "Software architect agent for designing implementation plans. Use this when "
        "you need to plan the implementation strategy for a task. Returns step-by-step "
        "plans, identifies critical files, and considers architectural trade-offs."
    ),
    disallowed_tools=["Agent", "ExitPlanMode", "Edit", "Write", "NotebookEdit"],
    source="built-in",
    model="inherit",
    get_system_prompt=_plan_system_prompt,
)

VERIFICATION_AGENT = AgentDefinition(
    agent_type="verification",
    when_to_use=(
        "Verification agent for checking implementation correctness. Use this after "
        "non-trivial tasks (3+ file edits, backend/API changes, infrastructure changes) "
        "to verify the work is correct before reporting completion."
    ),
    tools=["*"],
    disallowed_tools=[
        "Agent", "ExitPlanMode", "Edit", "Write", "NotebookEdit",
    ],
    source="built-in",
    model="inherit",
    background=True,
    get_system_prompt=_verification_system_prompt,
)

FORK_AGENT = AgentDefinition(
    agent_type="fork",
    when_to_use=(
        "Implicit fork — inherits full conversation context. Not selectable via "
        "subagent_type; triggered by omitting subagent_type when the fork experiment "
        "is active."
    ),
    tools=["*"],
    max_turns=200,
    model="inherit",
    permission_mode="default",
    source="built-in",
    get_system_prompt=_fork_system_prompt,
)

_BUILT_IN_AGENTS: list[AgentDefinition] = [
    GENERAL_PURPOSE_AGENT,
    EXPLORE_AGENT,
    PLAN_AGENT,
    VERIFICATION_AGENT,
    FORK_AGENT,
]


class AgentModelRegistry:
    """Registry of agent definitions, keyed by agent_type.

    Provides lookup and iteration over agent definitions. Built-in agents
    are pre-registered; user, project, and plugin agents can be added at
    runtime via ``register()``.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._definitions: dict[str, AgentDefinition] = {}

    def register(self, definition: AgentDefinition) -> None:
        """Register an agent definition, overwriting any existing entry."""
        self._definitions[definition.agent_type] = definition

    def get(self, agent_type: str) -> AgentDefinition | None:
        """Look up an agent definition by type."""
        return self._definitions.get(agent_type)

    def list_all(self) -> list[AgentDefinition]:
        """Return all registered agent definitions."""
        return list(self._definitions.values())

    def is_built_in(self, agent_type: str) -> bool:
        """Check if an agent type is a built-in."""
        agent = self._definitions.get(agent_type)
        return agent is not None and agent.source == "built-in"

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        # Register built-in agents
        for agent_def in _BUILT_IN_AGENTS:
            self._definitions[agent_def.agent_type] = agent_def

        # Allow config to pre-register additional agents
        for entry in cfg.get("agents", []):
            if isinstance(entry, dict):
                ad = AgentDefinition(**entry)
                self._definitions[ad.agent_type] = ad

        dispose = ctx.parent.register("agent_models", self)
        ctx.effect(dispose)
        return dispose


component = AgentModelRegistry()