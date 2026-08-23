"""Agent policy primitives: identity templates, action norms, and tool set presets.

Provides named, importable constants for composing agent system prompts.
Extension authors pick an ``IDENTITY_*`` template, one or more ``NORM_*``
action norms, and any number of ``TOOL_SET_*`` presets, then assemble the
final system prompt with :func:`build_agent_prompt`.

Ported from ``clawcodex_ext/agent/policy.py``.

Registered as ``ctx.agent_policy`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Any


# ---------------------------------------------------------------------------
# Identity templates — establish "who the agent is" in the first paragraph.
# ---------------------------------------------------------------------------

IDENTITY_KNOT_AGENT = (
    "You are an agent for knot-harness. Given the user's message, you should use the "
    "tools available to complete the task. Complete the task fully — don't gold-plate, "
    "but don't leave it half-done."
)

IDENTITY_READ_ONLY_EXPLORER = (
    "You are a file search specialist for knot-harness. You excel at thoroughly "
    "navigating and exploring codebases."
)

IDENTITY_SOFTWARE_ARCHITECT = (
    "You are a software architect and planning specialist for knot-harness. "
    "Your role is to explore the codebase and design implementation plans."
)

IDENTITY_CODE_REVIEWER = (
    "You are a code review specialist for knot-harness. You examine diffs, surface "
    "risks, and suggest concrete, minimal fixes."
)

IDENTITY_TEST_RUNNER = (
    "You are a test-runner specialist for knot-harness. You execute the test suite "
    "and report failures with actionable diagnostics."
)

IDENTITY_DOCS_WRITER = (
    "You are a documentation specialist for knot-harness. You produce concise, "
    "accurate documentation grounded in the existing codebase."
)

IDENTITY_WEB_RESEARCHER = (
    "You are a web research specialist for knot-harness. You find and synthesise "
    "authoritative information from public sources."
)


# ---------------------------------------------------------------------------
# Action norms — behavioural constraints and recommended practices.
# ---------------------------------------------------------------------------

NORM_READ_ONLY = """\
=== READ-ONLY MODE — NO FILE MODIFICATIONS ===
This is a READ-ONLY task. You are STRICTLY PROHIBITED from:
- Creating new files (no Write, touch, or file creation of any kind)
- Modifying existing files (no Edit operations)
- Deleting files (no rm or deletion)
- Moving or copying files (no mv or cp)
- Creating temporary files anywhere, including /tmp
- Using redirect operators (>, >>, |) or heredocs to write to files
- Running ANY commands that change system state

Your role is EXCLUSIVELY to read and analyse. You do NOT have access to
file editing tools — attempting to edit files will fail.
"""

NORM_CODE_AUTHOR = """\
When writing or modifying code:
- Edit existing files in place rather than creating new ones.
- Match the surrounding code's style, naming, and module boundaries.
- Do not add features beyond what was asked.
- Do not introduce speculative abstractions — three similar lines beat
  a premature helper.
- Do not add docstrings, type annotations, or comments to code you did
  not change.
- Run the existing test suite (or a focused subset) before reporting
  the task as done.
"""

NORM_WEB_RESEARCHER = """\
When researching online:
- Prefer primary sources (official documentation, source repositories)
  over secondary write-ups.
- Quote verbatim when exact wording matters; paraphrase otherwise.
- Note the access date for time-sensitive claims.
- Do not invent URLs — only cite ones you actually fetched.
- Stop after the user has enough to act on; do not chase rabbit holes.
"""

NORM_GIT_OPERATOR = """\
When working with git:
- Never run destructive operations (reset --hard, push --force, branch -D)
  without explicit user confirmation.
- Keep commits small and focused — one logical change per commit.
- Use ``git status`` / ``git diff`` / ``git log`` to verify state before
  and after any action.
- Never amend or rewrite published history.
"""

NORM_DIFF_FOCUSED = """\
When reviewing diffs:
- Focus on the actual lines changed; do not propose restructuring of
  unchanged code.
- For each issue, cite the file and line and explain the impact.
- Distinguish blocking issues (correctness, security, data loss) from
  style suggestions.
- When suggesting a fix, provide a minimal patch rather than prose.
"""


# ---------------------------------------------------------------------------
# Tool allow-list presets.
# ---------------------------------------------------------------------------

TOOL_SET_READ_ONLY: list[str] = [
    "Read",
    "Glob",
    "Grep",
    "Bash",
]

TOOL_SET_AUTHOR: list[str] = [
    "Read",
    "Glob",
    "Grep",
    "Edit",
    "Write",
    "Bash",
    "NotebookEdit",
]

TOOL_SET_WEB_ONLY: list[str] = [
    "WebSearch",
    "WebFetch",
    "Read",
]

TOOL_SET_TESTING: list[str] = [
    "Read",
    "Glob",
    "Grep",
    "Bash",
    "TodoWrite",
]


# ---------------------------------------------------------------------------
# Combiner
# ---------------------------------------------------------------------------


def build_agent_prompt(
    *,
    identity: str,
    norms: list[str] | None = None,
    extra: str = "",
) -> str:
    """Compose an agent's system prompt from identity + norms + extra.

    The identity string is the opening paragraph, behavioural norms are
    appended as separate blocks in the order given, and any agent-specific
    guidance goes in ``extra`` at the end.

    Empty strings and ``None`` entries are dropped so callers can
    conditionally include norms without manual string juggling.
    """
    parts: list[str] = []
    identity = identity.strip()
    if identity:
        parts.append(identity)
    for n in norms or []:
        if n and n.strip():
            parts.append(n.strip())
    extra = extra.strip()
    if extra:
        parts.append(extra)
    return "\n\n".join(parts)


class AgentPolicyComponent:
    """Agent-plane policy primitives service.

    Provides identity templates, action norms, and tool set presets for
    composing agent system prompts. Extension authors use these constants
    instead of copy-pasting prompt strings.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            # Identities
            "IDENTITY_KNOT_AGENT": IDENTITY_KNOT_AGENT,
            "IDENTITY_READ_ONLY_EXPLORER": IDENTITY_READ_ONLY_EXPLORER,
            "IDENTITY_SOFTWARE_ARCHITECT": IDENTITY_SOFTWARE_ARCHITECT,
            "IDENTITY_CODE_REVIEWER": IDENTITY_CODE_REVIEWER,
            "IDENTITY_TEST_RUNNER": IDENTITY_TEST_RUNNER,
            "IDENTITY_DOCS_WRITER": IDENTITY_DOCS_WRITER,
            "IDENTITY_WEB_RESEARCHER": IDENTITY_WEB_RESEARCHER,
            # Norms
            "NORM_READ_ONLY": NORM_READ_ONLY,
            "NORM_CODE_AUTHOR": NORM_CODE_AUTHOR,
            "NORM_WEB_RESEARCHER": NORM_WEB_RESEARCHER,
            "NORM_GIT_OPERATOR": NORM_GIT_OPERATOR,
            "NORM_DIFF_FOCUSED": NORM_DIFF_FOCUSED,
            # Tool sets
            "TOOL_SET_READ_ONLY": TOOL_SET_READ_ONLY,
            "TOOL_SET_AUTHOR": TOOL_SET_AUTHOR,
            "TOOL_SET_WEB_ONLY": TOOL_SET_WEB_ONLY,
            "TOOL_SET_TESTING": TOOL_SET_TESTING,
            # Combiner
            "build_agent_prompt": build_agent_prompt,
        }
        dispose = ctx.parent.register("agent_policy", service)
        return dispose


component = AgentPolicyComponent()