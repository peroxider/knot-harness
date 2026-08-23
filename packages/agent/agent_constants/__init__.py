"""Agent system constants: tool names, agent type identifiers, tool filtering
sets, and XML tag constants.

Centralizes the constant definitions that are shared across multiple agent
subsystems (subagent, agent-prompt, agent-routing, workflow). Ported from
``clawcodex_ext/agent/constants.py`` and ``clawcodex_ext/constants/xml.py``.

Registered as ``ctx.agent_constants`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Any

# --- Tool name constants ---
AGENT_TOOL_NAME = "Agent"
LEGACY_AGENT_TOOL_NAME = "Task"
WORKFLOW_TOOL_NAME = "Workflow"

# --- Built-in agent type identifiers ---
VERIFICATION_AGENT_TYPE = "verification"

# Built-in agents that run once and return a report — the parent never
# sends messages back to continue them. Skip the agentId/SendMessage/usage
# trailer for these to save tokens.
ONE_SHOT_BUILTIN_AGENT_TYPES: frozenset[str] = frozenset([
    "Explore",
    "Plan",
])

# --- Tool filtering sets ---

# Tools always blocked for ALL agents (built-in and custom).
# Mirrors ALL_AGENT_DISALLOWED_TOOLS from typescript/src/constants/tools.ts.
ALL_AGENT_DISALLOWED_TOOLS: frozenset[str] = frozenset([
    "TaskOutput",
    "ExitPlanMode",
    "EnterPlanMode",
    AGENT_TOOL_NAME,
    WORKFLOW_TOOL_NAME,  # Prevent recursive workflow execution inside subagents.
    "AskUserQuestion",
    "TaskStop",
    "Brief",
])

# Additional tools blocked for custom (non-built-in) agents.
CUSTOM_AGENT_DISALLOWED_TOOLS: frozenset[str] = frozenset([
    *ALL_AGENT_DISALLOWED_TOOLS,
])

# Whitelist of tools allowed for async (background) agents.
# "PowerShell" (via TS SHELL_TOOL_NAMES) is deliberately absent — this
# port has no PowerShell tool.
ASYNC_AGENT_ALLOWED_TOOLS: frozenset[str] = frozenset([
    "Read",
    "WebSearch",
    "TodoWrite",
    "Grep",
    "WebFetch",
    "Glob",
    "Bash",
    "Edit",
    "Write",
    "NotebookEdit",
    "Skill",
    "StructuredOutput",
    "ToolSearch",
    "EnterWorktree",
    "ExitWorktree",
    "TaskCreate",
    "TaskGet",
    "TaskList",
    "TaskUpdate",
    "Lkb",
])

# Default agent system prompt when agent definition doesn't provide one.
# Mirrors DEFAULT_AGENT_PROMPT from typescript/src/constants/prompts.ts.
DEFAULT_AGENT_PROMPT = (
    "You are an agent for knot-harness. Given the user's message, you should use the "
    "tools available to complete the task. Complete the task fully \u2014 don't gold-plate, "
    "but don't leave it half-done. When you complete the task, respond with a concise "
    "report covering what was done and any key findings \u2014 the caller will relay this "
    "to the user, so it only needs the essentials."
)

# Fork-specific constants
FORK_SUBAGENT_TYPE = "fork"
FORK_BOILERPLATE_TAG = "fork-boilerplate"
FORK_DIRECTIVE_PREFIX = "Your directive: "

# When an agent's allowlist exceeds this count, inline tool names in Agent-tool
# prompts are replaced with a count summary to avoid token blow-up.
MAX_INLINE_TOOL_DISPLAY: int = 20

# Minimal tool set for SOP-converted proxy agents. Domain tools load on demand
# via Skill (allowed_tools filter) or ToolSearch (deferred schemas).
POS_PROXY_BASE_TOOLS: frozenset[str] = frozenset([
    "Skill",
    "ToolSearch",
    "Agent",
    "Read",
    "TodoWrite",
    "StructuredOutput",
    "resource-catalog",
    "register-macro-workflow",
    "register-macro-from-trace",
    "promote-macro-workflow",
])

# Domain sub-agents: no codebase exploration — SDK via Skill + ToolSearch only.
POS_SOP_DOMAIN_AGENT_TOOLS: frozenset[str] = frozenset([
    "Skill",
    "ToolSearch",
    "Bash",
    "Read",
    "TodoWrite",
    "StructuredOutput",
    "resource-catalog",
    "register-macro-workflow",
    "register-macro-from-trace",
    "promote-macro-workflow",
])

# Base tools always kept visible when a skill's allowed_tools filter runs.
SKILL_CONTEXT_BASE_TOOLS: frozenset[str] = frozenset([
    "agent",
    "skill",
    "toolsearch",
    "bash",
    "read",
    "write",
    "edit",
    "glob",
    "grep",
    "listdir",
    "webfetch",
    "task",
    "todos",
    "advisor",
])

# --- XML tag constants (from clawcodex_ext/constants/xml.py) ---

COMMON_HELP_ARGS: tuple[str, ...] = ("help", "-h", "--help")
COMMON_INFO_ARGS: tuple[str, ...] = (
    "list", "show", "display", "current", "view", "get", "check",
    "describe", "print", "version", "about", "status", "?",
)

TASK_NOTIFICATION_TAG: str = "task-notification"
TASK_ID_TAG: str = "task-id"
TOOL_USE_ID_TAG: str = "tool-use-id"
OUTPUT_FILE_TAG: str = "output-file"
STATUS_TAG: str = "status"
SUMMARY_TAG: str = "summary"
RESULT_TAG: str = "result"
USAGE_TAG: str = "usage"
TOTAL_TOKENS_TAG: str = "total_tokens"
TOOL_USES_TAG: str = "tool_uses"
DURATION_MS_TAG: str = "duration_ms"
WORKTREE_TAG: str = "worktree"
WORKTREE_PATH_TAG: str = "worktree-path"
WORKTREE_BRANCH_TAG: str = "worktree-branch"


class AgentConstantsComponent:
    """Agent-plane constants service.

    Provides centralized access to agent system constants used by
    subagent, agent-prompt, agent-routing, and workflow subsystems.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            # Tool names
            "AGENT_TOOL_NAME": AGENT_TOOL_NAME,
            "LEGACY_AGENT_TOOL_NAME": LEGACY_AGENT_TOOL_NAME,
            "WORKFLOW_TOOL_NAME": WORKFLOW_TOOL_NAME,
            # Agent types
            "VERIFICATION_AGENT_TYPE": VERIFICATION_AGENT_TYPE,
            "ONE_SHOT_BUILTIN_AGENT_TYPES": ONE_SHOT_BUILTIN_AGENT_TYPES,
            # Tool filtering
            "ALL_AGENT_DISALLOWED_TOOLS": ALL_AGENT_DISALLOWED_TOOLS,
            "CUSTOM_AGENT_DISALLOWED_TOOLS": CUSTOM_AGENT_DISALLOWED_TOOLS,
            "ASYNC_AGENT_ALLOWED_TOOLS": ASYNC_AGENT_ALLOWED_TOOLS,
            # Prompts
            "DEFAULT_AGENT_PROMPT": DEFAULT_AGENT_PROMPT,
            # Fork
            "FORK_SUBAGENT_TYPE": FORK_SUBAGENT_TYPE,
            "FORK_BOILERPLATE_TAG": FORK_BOILERPLATE_TAG,
            "FORK_DIRECTIVE_PREFIX": FORK_DIRECTIVE_PREFIX,
            # Limits
            "MAX_INLINE_TOOL_DISPLAY": MAX_INLINE_TOOL_DISPLAY,
            # POS / SOP
            "POS_PROXY_BASE_TOOLS": POS_PROXY_BASE_TOOLS,
            "POS_SOP_DOMAIN_AGENT_TOOLS": POS_SOP_DOMAIN_AGENT_TOOLS,
            "SKILL_CONTEXT_BASE_TOOLS": SKILL_CONTEXT_BASE_TOOLS,
            # XML tags
            "COMMON_HELP_ARGS": COMMON_HELP_ARGS,
            "COMMON_INFO_ARGS": COMMON_INFO_ARGS,
            "TASK_NOTIFICATION_TAG": TASK_NOTIFICATION_TAG,
            "TASK_ID_TAG": TASK_ID_TAG,
            "TOOL_USE_ID_TAG": TOOL_USE_ID_TAG,
            "OUTPUT_FILE_TAG": OUTPUT_FILE_TAG,
            "STATUS_TAG": STATUS_TAG,
            "SUMMARY_TAG": SUMMARY_TAG,
            "RESULT_TAG": RESULT_TAG,
            "USAGE_TAG": USAGE_TAG,
            "TOTAL_TOKENS_TAG": TOTAL_TOKENS_TAG,
            "TOOL_USES_TAG": TOOL_USES_TAG,
            "DURATION_MS_TAG": DURATION_MS_TAG,
            "WORKTREE_TAG": WORKTREE_TAG,
            "WORKTREE_PATH_TAG": WORKTREE_PATH_TAG,
            "WORKTREE_BRANCH_TAG": WORKTREE_BRANCH_TAG,
        }
        dispose = ctx.parent.register("agent_constants", service)
        return dispose


component = AgentConstantsComponent()