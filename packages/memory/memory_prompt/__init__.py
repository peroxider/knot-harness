"""Memory system prompt builder.

Assembles the full memory system prompt section from the memory type
taxonomy, behavioral instructions, and MEMORY.md entrypoint content.
Used by the persona/instructions system to inject memory guidance into
the agent's system prompt.

Registered as ``ctx.memory_prompt`` on the Agent plane.

inject = ["memory_types", "parent"]
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

ENTRYPOINT_NAME = "MEMORY.md"
MAX_ENTRYPOINT_LINES = 200
MAX_ENTRYPOINT_BYTES = 25_000

DIR_EXISTS_GUIDANCE = (
    "This directory already exists — write to it directly with the "
    "Write tool (do not run mkdir or check for its existence)."
)


@dataclass(frozen=True)
class EntrypointTruncation:
    content: str
    line_count: int
    byte_count: int
    was_line_truncated: bool
    was_byte_truncated: bool


def _format_file_size(byte_count: int) -> str:
    if byte_count < 1024:
        return f"{byte_count}B"
    if byte_count < 1024 * 1024:
        return f"{byte_count / 1024:.1f}KB"
    return f"{byte_count / (1024 * 1024):.1f}MB"


def truncate_entrypoint_content(raw: str) -> EntrypointTruncation:
    """Truncate MEMORY.md content to line and byte caps."""
    trimmed = raw.strip()
    content_lines = trimmed.split("\n") if trimmed else []
    line_count = len(content_lines)
    byte_count = len(trimmed.encode("utf-8"))

    was_line_truncated = line_count > MAX_ENTRYPOINT_LINES
    was_byte_truncated = byte_count > MAX_ENTRYPOINT_BYTES

    if not was_line_truncated and not was_byte_truncated:
        return EntrypointTruncation(
            content=trimmed,
            line_count=line_count,
            byte_count=byte_count,
            was_line_truncated=False,
            was_byte_truncated=False,
        )

    truncated = (
        "\n".join(content_lines[:MAX_ENTRYPOINT_LINES])
        if was_line_truncated
        else trimmed
    )

    encoded = truncated.encode("utf-8")
    if len(encoded) > MAX_ENTRYPOINT_BYTES:
        cut_at = encoded.rfind(b"\n", 0, MAX_ENTRYPOINT_BYTES)
        if cut_at <= 0:
            cut_at = MAX_ENTRYPOINT_BYTES
        truncated = encoded[:cut_at].decode("utf-8", errors="ignore")

    if was_byte_truncated and not was_line_truncated:
        reason = (
            f"{_format_file_size(byte_count)} "
            f"(limit: {_format_file_size(MAX_ENTRYPOINT_BYTES)}) — "
            f"index entries are too long"
        )
    elif was_line_truncated and not was_byte_truncated:
        reason = f"{line_count} lines (limit: {MAX_ENTRYPOINT_LINES})"
    else:
        reason = f"{line_count} lines and {_format_file_size(byte_count)}"

    warning = (
        f"\n\n> WARNING: {ENTRYPOINT_NAME} is {reason}. Only part of it "
        f"was loaded. Keep index entries to one line under ~200 chars; "
        f"move detail into topic files."
    )

    return EntrypointTruncation(
        content=truncated + warning,
        line_count=line_count,
        byte_count=byte_count,
        was_line_truncated=was_line_truncated,
        was_byte_truncated=was_byte_truncated,
    )


def build_memory_prompt(
    memory_types: dict,
    *,
    display_name: str,
    memory_dir: str,
    entrypoint_content: str = "",
    extra_guidelines: Iterable[str] | None = None,
    skip_index: bool = False,
) -> str:
    """Assemble the full memory system prompt section.

    Parameters:
        memory_types: The memory_types service dict (from ctx.memory_types).
        display_name: Human-readable label (e.g. "auto memory").
        memory_dir: Path to the memory directory.
        entrypoint_content: Pre-loaded MEMORY.md content.
        extra_guidelines: Additional guideline lines to append.
        skip_index: If True, omit the two-step save process.
    """
    lines: list[str] = [
        f"# {display_name}",
        "",
        f"You have a persistent, file-based memory system at `{memory_dir}`. {DIR_EXISTS_GUIDANCE}",
        "",
        "You should build up this memory system over time so that future "
        "conversations can have a complete picture of who the user is, "
        "how they'd like to collaborate with you, what behaviors to avoid "
        "or repeat, and the context behind the work the user gives you.",
        "",
        "If the user explicitly asks you to remember something, save it "
        "immediately as whichever type fits best. If they ask you to "
        "forget something, find and remove the relevant entry.",
        "",
        memory_types["types_section"],
        memory_types["what_not_to_save"],
        "",
    ]

    # How to save section
    lines.append("## How to save memories")
    lines.append("")
    if skip_index:
        lines.extend([
            "Write each memory to its own file (e.g., `user_role.md`, "
            "`feedback_testing.md`) using this frontmatter format:",
            "",
            memory_types["frontmatter_example"],
            "",
            "- Keep the name, description, and type fields in memory "
            "files up-to-date with the content",
            "- Organize memory semantically by topic, not chronologically",
            "- Update or remove memories that turn out to be wrong or outdated",
            "- Do not write duplicate memories. First check if there is "
            "an existing memory you can update before writing a new one.",
        ])
    else:
        lines.extend([
            "Saving a memory is a two-step process:",
            "",
            "**Step 1** — write the memory to its own file (e.g., "
            "`user_role.md`, `feedback_testing.md`) using this "
            "frontmatter format:",
            "",
            memory_types["frontmatter_example"],
            "",
            f"**Step 2** — add a pointer to that file in `{ENTRYPOINT_NAME}`. "
            f"`{ENTRYPOINT_NAME}` is an index, not a memory — each entry "
            "should be one line, under ~150 characters: "
            "`- [Title](file.md) — one-line hook`. It has no frontmatter. "
            f"Never write memory content directly into `{ENTRYPOINT_NAME}`.",
            "",
            f"- `{ENTRYPOINT_NAME}` is always loaded into your conversation "
            f"context — it is truncated after {MAX_ENTRYPOINT_LINES} lines "
            f"or {_format_file_size(MAX_ENTRYPOINT_BYTES)}, whichever comes "
            "first, so keep the index concise (one short line per entry; "
            "long or many entries lose the tail)",
            "- Keep the name, description, and type fields in memory "
            "files up-to-date with the content",
            "- Organize memory semantically by topic, not chronologically",
            "- Update or remove memories that turn out to be wrong or outdated",
            "- Do not write duplicate memories. First check if there is "
            "an existing memory you can update before writing a new one.",
        ])

    lines.append("")
    lines.append(memory_types["when_to_access"])
    lines.append("")
    lines.append(memory_types["trusting_recall"])
    lines.append("")
    lines.extend([
        "## Memory and other forms of persistence",
        "Memory is one of several persistence mechanisms available to you "
        "as you assist the user in a given conversation. The distinction "
        "is often that memory can be recalled in future conversations and "
        "should not be used for persisting information that is only useful "
        "within the scope of the current conversation.",
        "- When to use or update a plan instead of memory: If you are "
        "about to start a non-trivial implementation task and would like "
        "to reach alignment with the user on your approach you should use "
        "a Plan rather than saving this information to memory.",
        "- When to use or update tasks instead of memory: When you need "
        "to break your work in current conversation into discrete steps "
        "or keep track of your progress use tasks instead of saving to "
        "memory.",
        "",
    ])

    if extra_guidelines:
        for guideline in extra_guidelines:
            if guideline:
                lines.append(guideline)
        lines.append("")

    # Searching past context
    lines.extend([
        "## Searching past context",
        "",
        "When looking for past context:",
        "1. Search topic files in your memory directory:",
        "```",
        f'Grep with pattern="<search term>" path="{memory_dir}" glob="*.md"',
        "```",
        "2. Session transcript logs (last resort — large files, slow):",
        "```",
        'Grep with pattern="<search term>" path="<sessions_dir>/" glob="*.jsonl"',
        "```",
        "Use narrow search terms (error messages, file paths, function "
        "names) rather than broad keywords.",
        "",
    ])

    # Entrypoint content
    if entrypoint_content.strip():
        truncation = truncate_entrypoint_content(entrypoint_content)
        lines.extend([f"## {ENTRYPOINT_NAME}", "", truncation.content])
    else:
        lines.extend([
            f"## {ENTRYPOINT_NAME}",
            "",
            f"Your {ENTRYPOINT_NAME} is currently empty. When you save "
            "new memories, they will appear here.",
        ])

    return "\n".join(lines)


class MemoryPromptComponent:
    """Agent-plane memory prompt assembly service.

    Builds the full memory system prompt section from the memory
    type taxonomy and an optional MEMORY.md entrypoint. Depends on
    ``memory_types`` for the prompt-text constants.

    inject = ["memory_types", "parent"]
    """

    inject = ["memory_types", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        memory_types = ctx.memory_types

        def build(**kwargs: Any) -> str:
            return build_memory_prompt(memory_types, **kwargs)

        service = {
            "build": build,
            "ENTRYPOINT_NAME": ENTRYPOINT_NAME,
            "MAX_ENTRYPOINT_LINES": MAX_ENTRYPOINT_LINES,
            "MAX_ENTRYPOINT_BYTES": MAX_ENTRYPOINT_BYTES,
            "truncate_entrypoint_content": truncate_entrypoint_content,
        }
        dispose = ctx.parent.register("memory_prompt", service)
        return dispose


component = MemoryPromptComponent()