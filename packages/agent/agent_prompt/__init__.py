"""Agent prompt generation service.

Generates the Agent tool description prompt and resolves system prompts
for sub-agents. Used by the subagent tool to describe available agent
types to the parent agent and to determine the system prompt for spawned
agents.

Registered as ``ctx.agent_prompt`` on the Agent plane.

inject = ["agent_models", "parent"]
"""

from __future__ import annotations

from typing import Any

# Tool name constants used in prompts
_FILE_READ_TOOL_NAME = "Read"
_FILE_WRITE_TOOL_NAME = "Write"
_GLOB_TOOL_NAME = "Glob"
_AGENT_TOOL_NAME = "Agent"
_SEND_MESSAGE_TOOL_NAME = "SendMessage"

# When an agent's allowlist exceeds this count, inline tool names in
# Agent-tool prompts are replaced with a count summary to avoid token blow-up.
MAX_INLINE_TOOL_DISPLAY: int = 20

# Default agent system prompt when agent definition doesn't provide one.
DEFAULT_AGENT_PROMPT = (
    "You are an agent for knot-harness. Given the user's message, you should use the "
    "tools available to complete the task. Complete the task fully — don't gold-plate, "
    "but don't leave it half-done. When you complete the task, respond with a concise "
    "report covering what was done and any key findings — the caller will relay this "
    "to the user, so it only needs the essentials."
)

FORK_SUBAGENT_TYPE = "fork"


def _get_tools_description(agent: Any) -> str:
    """Build a human-readable description of an agent's available tools."""
    tools = agent.tools
    disallowed = agent.disallowed_tools

    has_allowlist = tools is not None and len(tools) > 0
    has_denylist = disallowed is not None and len(disallowed) > 0

    if has_allowlist and has_denylist:
        deny_set = set(disallowed)
        effective = [t for t in tools if t not in deny_set]
        if not effective:
            return "None"
        if len(effective) > MAX_INLINE_TOOL_DISPLAY:
            return f"{len(effective)} tools (use Skill or ToolSearch to load domain tools)"
        return ", ".join(effective)
    elif has_allowlist:
        if len(tools) > MAX_INLINE_TOOL_DISPLAY:
            return f"{len(tools)} tools (use Skill or ToolSearch to load domain tools)"
        return ", ".join(tools)
    elif has_denylist:
        return f"All tools except {', '.join(disallowed)}"
    return "All tools"


def format_agent_line(agent: Any) -> str:
    """Format one agent line: ``- type: whenToUse (Tools: ...)``."""
    tools_desc = _get_tools_description(agent)
    return f"- {agent.agent_type}: {agent.when_to_use} (Tools: {tools_desc})"


def get_agent_prompt(
    agent_definitions: list[Any],
    *,
    allow_async: bool = True,
    allow_fork: bool = False,
    is_coordinator: bool = False,
) -> str:
    """Build the full prompt for the Agent tool.

    ``is_coordinator``: return only the shared header — the coordinator
    system prompt already carries usage notes, examples, and
    when-not-to-use guidance.
    """
    agent_list = "\n".join(format_agent_line(a) for a in agent_definitions)

    shared = (
        f"Launch a new agent to handle complex, multi-step tasks autonomously.\n\n"
        f"The {_AGENT_TOOL_NAME} tool launches specialized agents (subprocesses) that "
        f"autonomously handle complex tasks. Each agent type has specific capabilities "
        f"and tools available to it.\n\n"
        f"Available agent types and the tools they have access to:\n"
        f"{agent_list}\n\n"
        f"When using the {_AGENT_TOOL_NAME} tool, specify a subagent_type parameter "
        f"to select which agent type to use. If omitted, the general-purpose agent is used."
    )

    if is_coordinator:
        return shared

    when_not_to_use = (
        f"\nWhen NOT to use the {_AGENT_TOOL_NAME} tool:\n"
        f"- If you want to read a specific file path, use the {_FILE_READ_TOOL_NAME} tool "
        f"or the {_GLOB_TOOL_NAME} tool instead of the {_AGENT_TOOL_NAME} tool, "
        f"to find the match more quickly\n"
        f'- If you are searching for a specific class definition like "class Foo", '
        f"use the {_GLOB_TOOL_NAME} tool instead, to find the match more quickly\n"
        f"- If you are searching for code within a specific file or set of 2-3 files, "
        f"use the {_FILE_READ_TOOL_NAME} tool instead of the {_AGENT_TOOL_NAME} tool, "
        f"to find the match more quickly\n"
        f"- Other tasks that are not related to the agent descriptions above\n"
    )

    writing_the_prompt = (
        f"\n## Writing the prompt\n\n"
        f"Brief the agent like a smart colleague who just walked into the room — "
        f"it hasn't seen this conversation, doesn't know what you've tried, doesn't "
        f"understand why this task matters.\n"
        f"- Explain what you're trying to accomplish and why.\n"
        f"- Describe what you've already learned or ruled out.\n"
        f"- Give enough context about the surrounding problem that the agent can make "
        f"judgment calls rather than just following a narrow instruction.\n"
        f'- If you need a short response, say so ("report in under 200 words").\n'
        f"- Lookups: hand over the exact command. Investigations: hand over the question "
        f"— prescribed steps become dead weight when the premise is wrong.\n\n"
        f"Terse command-style prompts produce shallow, generic work.\n\n"
        f"**Never delegate understanding.** Don't write \"based on your findings, fix the "
        f'bug" or "based on the research, implement it." Those phrases push synthesis '
        f"onto the agent instead of doing it yourself. Write prompts that prove you "
        f"understood: include file paths, line numbers, what specifically to change.\n"
    )

    usage_parts = [
        f"\nUsage notes:\n"
        f"- The **`prompt` field is REQUIRED** — the tool will error if it is "
        f"missing. Always provide a complete, self-contained task description "
        f"for the agent to execute.",
        f"- Always include a short description (3-5 words) summarizing what the agent will do",
    ]

    if allow_async:
        usage_parts.append(
            f"- You can optionally run agents in the background using the run_in_background "
            f"parameter. When an agent runs in the background, you will be automatically "
            f"notified when it completes — do NOT sleep, poll, or proactively check on "
            f"its progress. Continue with other work or respond to the user instead.\n"
            f"- **Foreground vs background**: Use foreground (default) when you need the "
            f"agent's results before you can proceed — e.g., research agents whose "
            f"findings inform your next steps. Use background when you have genuinely "
            f"independent work to do in parallel."
        )

    usage_parts.extend(
        [
            f"- When the agent is done, it will return a single message back to you. "
            f"The result returned by the agent is not visible to the user. To show the "
            f"user the result, you should send a text message back to the user with a "
            f"concise summary of the result.",
            f"- To continue a previously spawned agent, use {_SEND_MESSAGE_TOOL_NAME} "
            f"with the agent's ID or name as the `to` field. The agent resumes with its "
            f"full context preserved. Each Agent invocation starts fresh — provide a "
            f"complete task description.",
            f"- The agent's outputs should generally be trusted",
            f"- Clearly tell the agent whether you expect it to write code or just to do "
            f"research (search, file reads, web fetches, etc.), since it is not aware of "
            f"the user's intent",
            f"- If the agent description mentions that it should be used proactively, then "
            f"you should try your best to use it without the user having to ask for it "
            f"first. Use your judgement.",
            f'- If the user specifies that they want you to run agents "in parallel", '
            f"you MUST send a single message with multiple {_AGENT_TOOL_NAME} tool use "
            f"content blocks. For example, if you need to launch both a build-validator "
            f"agent and a test-runner agent in parallel, send a single message with both "
            f"tool calls.",
        ]
    )
    usage_notes = "\n".join(usage_parts)

    examples = (
        f"\nExample usage:\n\n"
        f"<example_agent_descriptions>\n"
        f'"test-runner": use this agent after you are done writing code to run tests\n'
        f'"greeting-responder": use this agent to respond to user greetings with a friendly joke\n'
        f"</example_agent_descriptions>\n\n"
        f"<example>\n"
        f'user: "Please write a function that checks if a number is prime"\n'
        f"assistant: I'm going to use the {_FILE_WRITE_TOOL_NAME} tool to write the following code:\n"
        f"<code>\n"
        f"def is_prime(n):\n"
        f"    if n <= 1:\n"
        f"        return False\n"
        f"    for i in range(2, int(n**0.5) + 1):\n"
        f"        if n % i == 0:\n"
        f"            return False\n"
        f"    return True\n"
        f"</code>\n"
        f"<commentary>\n"
        f"Since a significant piece of code was written and the task was completed, "
        f"now use the test-runner agent to run the tests\n"
        f"</commentary>\n"
        f"assistant: Uses the {_AGENT_TOOL_NAME} tool to launch the test-runner agent\n"
        f"</example>\n\n"
        f"<example>\n"
        f'user: "Hello"\n'
        f"<commentary>\n"
        f"Since the user is greeting, use the greeting-responder agent to respond with a friendly joke\n"
        f"</commentary>\n"
        f'assistant: "I\'m going to use the {_AGENT_TOOL_NAME} tool to launch the greeting-responder agent"\n'
        f"</example>"
    )

    return f"{shared}\n{when_not_to_use}\n{usage_notes}\n{writing_the_prompt}\n{examples}"


def get_agent_system_prompt(
    agent_definition: Any,
    parent_system_prompt: str | list | None = None,
) -> str | list:
    """Get the system prompt for an agent.

    For built-in agents: uses the agent's own system prompt.
    For fork agents: uses the parent's system prompt.
    For custom agents: uses the agent's system prompt, falling back to a default.
    """
    # Fork agents inherit parent system prompt
    if agent_definition.agent_type == FORK_SUBAGENT_TYPE and parent_system_prompt:
        return parent_system_prompt

    # Use agent's own prompt generator
    prompt = agent_definition.get_system_prompt()
    if prompt:
        reminder = agent_definition.critical_system_reminder
        if reminder and reminder not in prompt:
            return f"{prompt}\n\n{reminder}"
        return prompt

    # Fallback to default
    return DEFAULT_AGENT_PROMPT


class AgentPromptService:
    """Agent-plane prompt generation service.

    Provides functions for building the Agent tool description and
    resolving system prompts for sub-agents. Depends on the host-level
    agent model registry to enumerate available agent types.

    inject = ["agent_models", "parent"]
    """

    inject = ["agent_models", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        agent_models = ctx.agent_models

        service = {
            "format_agent_line": format_agent_line,
            "get_agent_prompt": lambda **kw: get_agent_prompt(
                agent_models.list_all(), **kw
            ),
            "get_agent_system_prompt": get_agent_system_prompt,
        }

        dispose = ctx.parent.register("agent_prompt", service)
        return dispose


component = AgentPromptService()