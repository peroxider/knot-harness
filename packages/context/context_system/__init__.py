"""Context system — runtime context assembly for the agent system prompt.

Builds the "Runtime Context" section injected into the system prompt:
workspace snapshot, git status, and CLAUDE.md / project instruction files.
Ported from ``clawcodex_ext/context_system/`` (builder.py, git_context.py,
clawcodex_md.py, workspace_snapshot.py).

Registered as ``ctx.context_system`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import os
import subprocess
from datetime import date
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_INSTRUCTION_FILES = ("CLAUDE.md", "CLAUDE.MD", "AGENTS.md")


def _find_instruction_file(directory: Path | str) -> Path | None:
    """Find the first available instruction file in *directory*."""
    d = Path(directory)
    for name in _INSTRUCTION_FILES:
        candidate = d / name
        if candidate.is_file():
            return candidate
    return None


def _read_instruction_file(directory: Path | str) -> str | None:
    """Read the CLAUDE.md (or variant) from *directory*, returning content or None."""
    path = _find_instruction_file(directory)
    if path is None:
        return None
    try:
        content = path.read_text(encoding="utf-8")
        if content.strip():
            return content.strip()
    except (OSError, UnicodeDecodeError):
        pass
    return None


def _build_workspace_section(root: Path, cwd: Path) -> str:
    """Build a workspace snapshot section."""
    lines = [
        "## Runtime Context",
        f"- Today's date: {date.today().isoformat()}",
        f"- Workspace root: {root}",
        f"- Current directory: {cwd}",
    ]

    try:
        py_count = sum(1 for _ in root.rglob("*.py") if _.is_file())
        lines.append(f"- Python files: {py_count}")
    except (OSError, PermissionError):
        pass

    try:
        test_count = sum(
            1 for _ in root.rglob("test_*.py") if _.is_file()
        ) + sum(1 for _ in root.rglob("*_test.py") if _.is_file())
        lines.append(f"- Test files: {test_count}")
    except (OSError, PermissionError):
        pass

    try:
        entries = sorted(
            e.name for e in root.iterdir()
            if not e.name.startswith(".") and not e.name.startswith("__")
        )[:20]
        if entries:
            lines.append(f"- Top-level entries: {', '.join(entries)}")
    except (OSError, PermissionError):
        pass

    return "\n".join(lines)


def _build_git_section(cwd: Path) -> str:
    """Build a git status section. Returns empty string if not a git repo."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd),
            timeout=5,
        )
        if result.returncode != 0:
            return ""

        branch_result = subprocess.run(
            ["git", "branch", "--show-current"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd),
            timeout=5,
        )
        branch = branch_result.stdout.strip() if branch_result.returncode == 0 else ""

        changes = result.stdout.strip()
        if not changes and not branch:
            return ""

        lines = ["## Git Context"]
        if branch:
            lines.append(f"- Branch: {branch}")
        if changes:
            changed_files = len([l for l in changes.split("\n") if l.strip()])
            lines.append(f"- Changed files: {changed_files}")
            preview = changes.split("\n")[:10]
            for line in preview:
                if line.strip():
                    lines.append(f"  {line.strip()}")
            if changed_files > 10:
                lines.append(f"  ... and {changed_files - 10} more")
        return "\n".join(lines)

    except (subprocess.SubprocessError, OSError, FileNotFoundError):
        return ""


def build_context_prompt(
    workspace_root: str | Path,
    *,
    cwd: str | Path | None = None,
) -> str:
    """Build the full runtime context prompt string.

    Assembles workspace info, git status, and CLAUDE.md content into
    a single prompt section for injection into the system prompt.
    """
    root = Path(workspace_root).expanduser().resolve()
    current = Path(cwd).expanduser().resolve() if cwd is not None else root

    sections: list[str] = []

    try:
        sections.append(_build_workspace_section(root, current))
    except Exception:
        sections.append(
            f"## Runtime Context\n- Today's date: {date.today().isoformat()}\n"
            f"- Workspace root: {root}"
        )

    git_section = _build_git_section(current)
    if git_section:
        sections.append(git_section)

    instructions = _read_instruction_file(root)
    if instructions:
        sections.append(f"## Project Instructions\n{instructions}")
    elif current != root:
        instructions = _read_instruction_file(current)
        if instructions:
            sections.append(f"## Project Instructions\n{instructions}")

    return "\n\n".join(sections)


class ContextSystemComponent:
    """Agent-plane context assembly service.

    Builds the runtime context section of the system prompt from
    workspace information, git status, and project instruction files.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "build_context_prompt": build_context_prompt,
            "find_instruction_file": _find_instruction_file,
            "read_instruction_file": _read_instruction_file,
        }
        dispose = ctx.parent.register("context_system", service)
        return dispose


component = ContextSystemComponent()