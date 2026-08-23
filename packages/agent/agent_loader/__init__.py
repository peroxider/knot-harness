"""Agent loader — discovers agent definitions from markdown files on disk.

Scans configured directories for ``.md`` files with YAML frontmatter
defining agent types, then registers them with the ``agent_models``
registry. Supports user, project, and managed directories with last-wins
override semantics.

Registered as ``ctx.agent_loader`` on the Agent plane.

inject = ["agent_models", "parent"]
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# YAML frontmatter delimiter pattern: ---\n...\n---
_FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


@dataclass
class AgentFrontmatter:
    """Parsed YAML frontmatter from an agent markdown file."""

    agent_type: str
    when_to_use: str = ""
    tools: list[str] | None = None
    source: str = "user"
    model: str | None = None
    provider: str | None = None
    permission_mode: str = "default"
    max_turns: int | None = None
    background: bool = False
    disallowed_tools: list[str] | None = None
    skills: list[str] | None = None
    critical_system_reminder: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class DiscoveredAgent:
    """An agent definition discovered from a markdown file."""

    file_path: Path
    frontmatter: AgentFrontmatter
    body: str
    source: str  # "user", "project", "managed"


def parse_agent_markdown(content: str, file_path: Path | str) -> tuple[AgentFrontmatter | None, str]:
    """Parse a markdown string into (frontmatter, body).

    Returns (None, content) if no valid frontmatter is found.
    """
    m = _FRONTMATTER_RE.match(content)
    if not m:
        return None, content

    try:
        import yaml

        raw = yaml.safe_load(m.group(1))
    except Exception:
        logger.debug("Failed to parse YAML frontmatter in %s", file_path)
        return None, content

    if not isinstance(raw, dict):
        return None, content

    body = content[m.end() :]

    fm = AgentFrontmatter(
        agent_type=raw.get("agent_type", raw.get("name", "")),
        when_to_use=raw.get("when_to_use", raw.get("description", "")),
        tools=raw.get("tools"),
        source=raw.get("source", "user"),
        model=raw.get("model"),
        provider=raw.get("provider"),
        permission_mode=raw.get("permission_mode", "default"),
        max_turns=raw.get("max_turns"),
        background=raw.get("background", False),
        disallowed_tools=raw.get("disallowed_tools"),
        skills=raw.get("skills"),
        critical_system_reminder=raw.get("critical_system_reminder"),
        extra={k: v for k, v in raw.items() if k not in _KNOWN_FRONTMATTER_KEYS},
    )

    if not fm.agent_type:
        return None, content

    return fm, body


_KNOWN_FRONTMATTER_KEYS = frozenset({
    "agent_type", "name", "when_to_use", "description", "tools",
    "source", "model", "provider", "permission_mode", "max_turns",
    "background", "disallowed_tools", "skills", "critical_system_reminder",
})


def _find_agent_files(directory: Path) -> list[Path]:
    """Recursively find all ``.md`` files in *directory*."""
    if not directory.is_dir():
        return []
    files: list[Path] = []
    for entry in sorted(directory.rglob("*.md")):
        if entry.is_file():
            files.append(entry)
    return files


def _resolve_agent_dirs(cwd: str | Path) -> dict[str, Path]:
    """Return the user, project, and managed agent directories for *cwd*."""
    cwd = Path(cwd).resolve()
    home = Path.home()

    return {
        "user": home / ".knot" / "agents",
        "project": cwd / ".knot" / "agents",
        "managed": home / ".knot" / "managed" / "agents",
    }


class AgentLoaderService:
    """Agent-plane agent discovery and registration service.

    Scans on-disk directories for agent markdown files, parses their
    frontmatter, and registers discovered agents with the ``agent_models``
    registry. Supports last-wins override (user < project < managed).

    inject = ["agent_models", "parent"]
    """

    inject = ["agent_models", "parent"]

    def __init__(self) -> None:
        self._cache: dict[str, list[DiscoveredAgent]] = {}

    def clear_cache(self) -> None:
        """Drop the discovery cache. Call after on-disk agent changes."""
        self._cache.clear()

    def load_agents_from_dir(self, directory: Path, source: str = "user") -> list[DiscoveredAgent]:
        """Discover and parse all agent markdown files in *directory*."""
        discovered: list[DiscoveredAgent] = []
        for file_path in _find_agent_files(directory):
            try:
                content = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                logger.warning("Failed to read agent file %s: %s", file_path, exc)
                continue

            fm, body = parse_agent_markdown(content, file_path)
            if fm is None:
                continue

            discovered.append(DiscoveredAgent(
                file_path=file_path,
                frontmatter=fm,
                body=body,
                source=source,
            ))

        return discovered

    def load_agents_from_config(self, cwd: str | Path) -> list[DiscoveredAgent]:
        """Discover agents from all configured directories for *cwd*.

        Scans user, project, and managed directories. Results are cached
        per cwd; call ``clear_cache()`` to force a refresh.

        Merge order (last-wins): user < project < managed.
        """
        cwd_key = str(Path(cwd).resolve())
        cached = self._cache.get(cwd_key)
        if cached is not None:
            return list(cached)

        dirs = _resolve_agent_dirs(cwd)
        all_discovered: list[DiscoveredAgent] = []

        for source_key in ("user", "project", "managed"):
            directory = dirs[source_key]
            discovered = self.load_agents_from_dir(directory, source=source_key)
            all_discovered.extend(discovered)

        self._cache[cwd_key] = all_discovered
        return list(all_discovered)

    def discover_and_register(self, cwd: str | Path) -> int:
        """Discover agents from disk and register them with ``agent_models``.

        Returns the number of agents registered. Built-in agents are never
        overwritten by disk agents; user/project/managed agents with the
        same ``agent_type`` as a built-in are skipped with a warning.

        Last-wins merge: if two disk agents share the same ``agent_type``,
        the last one discovered (managed > project > user) wins.
        """
        discovered = self.load_agents_from_config(cwd)
        registered = 0

        for da in discovered:
            fm = da.frontmatter

            # Build the system prompt from the markdown body
            def _make_prompt(body: str = da.body) -> str:
                return body

            from ..agent_model import AgentDefinition

            definition = AgentDefinition(
                agent_type=fm.agent_type,
                when_to_use=fm.when_to_use,
                tools=fm.tools,
                source=fm.source,  # type: ignore[arg-type]
                model=fm.model,
                provider=fm.provider,
                permission_mode=fm.permission_mode,
                max_turns=fm.max_turns,
                background=fm.background,
                disallowed_tools=fm.disallowed_tools,
                skills=fm.skills,
                get_system_prompt=_make_prompt,
                critical_system_reminder=fm.critical_system_reminder,
            )

            # Don't overwrite built-ins
            if self._agent_models.is_built_in(fm.agent_type):
                logger.debug(
                    "Skipping disk agent %r — would overwrite built-in",
                    fm.agent_type,
                )
                continue

            self._agent_models.register(definition)
            registered += 1

        return registered

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._agent_models = ctx.agent_models
        cfg = config or {}

        # Auto-discover on startup if cwd is provided
        cwd = cfg.get("cwd")
        if cwd is not None:
            try:
                n = self.discover_and_register(cwd)
                if n > 0:
                    logger.info("Registered %d agent(s) from disk", n)
            except Exception:
                logger.exception("Agent discovery failed; continuing with built-ins only")

        service = {
            "load_agents_from_dir": self.load_agents_from_dir,
            "load_agents_from_config": self.load_agents_from_config,
            "discover_and_register": self.discover_and_register,
            "clear_cache": self.clear_cache,
            "parse_agent_markdown": parse_agent_markdown,
            "AgentFrontmatter": AgentFrontmatter,
            "DiscoveredAgent": DiscoveredAgent,
        }
        dispose = ctx.parent.register("agent_loader", service)
        return dispose


component = AgentLoaderService()