"""Skill search — semantic skill discovery over the skill registry.

Provides keyword and fuzzy search over registered skills, matching
against skill names, descriptions, and content. Returns scored results
ordered by relevance.

Registered as ``ctx.skill_search`` on the Agent plane.

inject = ["skills", "parent"]
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass
class SkillMatch:
    """A search result matching a skill."""

    skill_name: str
    score: float  # 0.0 to 1.0, higher is better
    matched_field: str  # "name", "description", "content", "aliases"
    matched_text: str
    description: str = ""


# ── Scoring weights ──

WEIGHT_NAME = 1.0
WEIGHT_ALIAS = 0.9
WEIGHT_DESCRIPTION = 0.6
WEIGHT_CONTENT = 0.3
WEIGHT_PREFIX = 0.8
WEIGHT_PARTIAL = 0.4


def _tokenize(text: str) -> list[str]:
    """Split text into lowercase tokens for matching."""
    return re.findall(r"[a-zA-Z0-9_-]+", text.lower())


def _score_field(query: str, text: str, weight: float) -> tuple[float, str]:
    """Score a single field against the query.

    Returns (score, matched_text) where score is 0.0-1.0 weighted.
    """
    if not text or not query:
        return (0.0, "")

    query_lower = query.lower().strip()
    text_lower = text.lower()
    query_tokens = _tokenize(query_lower)

    if not query_tokens:
        return (0.0, "")

    # Exact match
    if query_lower == text_lower:
        return (weight, text.strip())

    # Prefix match
    if text_lower.startswith(query_lower):
        return (weight * WEIGHT_PREFIX, text[:len(query) + 20].strip())

    # Substring match
    idx = text_lower.find(query_lower)
    if idx >= 0:
        start = max(0, idx - 5)
        end = min(len(text), idx + len(query) + 30)
        return (weight * 0.7, text[start:end].strip())

    # Token-level matching
    text_tokens = _tokenize(text_lower)
    matched = 0
    for qt in query_tokens:
        for tt in text_tokens:
            if qt in tt or tt in qt:
                matched += 1
                break

    if matched > 0:
        token_score = matched / len(query_tokens)
        return (weight * WEIGHT_PARTIAL * token_score, text[:80].strip())

    return (0.0, "")


def search(
    query: str,
    skills: Any,
    *,
    max_results: int = 10,
    min_score: float = 0.1,
) -> list[SkillMatch]:
    """Search registered skills for matches to *query*.

    Searches across skill names, descriptions, aliases, and content.
    Results are ordered by relevance score (descending).
    """
    if not query or not query.strip():
        return []

    results: list[SkillMatch] = []

    for name in skills.list():
        try:
            skill_def = skills.get(name)
        except (KeyError, AttributeError):
            continue

        description = getattr(skill_def, "description", "")
        content = getattr(skill_def, "content", "")
        aliases = getattr(skill_def, "aliases", [])
        if not isinstance(aliases, list):
            aliases = []

        best_score = 0.0
        best_field = ""
        best_text = ""

        # Score name
        s, t = _score_field(query, name, WEIGHT_NAME)
        if s > best_score:
            best_score, best_field, best_text = s, "name", t

        # Score description
        s, t = _score_field(query, description, WEIGHT_DESCRIPTION)
        if s > best_score:
            best_score, best_field, best_text = s, "description", t

        # Score aliases
        for alias in aliases:
            s, t = _score_field(query, alias, WEIGHT_ALIAS)
            if s > best_score:
                best_score, best_field, best_text = s, "aliases", t

        # Score content (lower weight)
        s, t = _score_field(query, content, WEIGHT_CONTENT)
        if s > best_score:
            best_score, best_field, best_text = s, "content", t

        if best_score >= min_score:
            results.append(SkillMatch(
                skill_name=name,
                score=round(best_score, 3),
                matched_field=best_field,
                matched_text=best_text,
                description=description,
            ))

    results.sort(key=lambda r: r.score, reverse=True)
    return results[:max_results]


def find_by_keyword(
    keyword: str,
    skills: Any,
    *,
    max_results: int = 5,
) -> list[SkillMatch]:
    """Find skills matching a single keyword (convenience wrapper)."""
    return search(keyword, skills, max_results=max_results, min_score=0.0)


def find_by_prefix(
    prefix: str,
    skills: Any,
    *,
    max_results: int = 10,
) -> list[str]:
    """Find skill names that start with *prefix*."""
    if not prefix:
        return []
    prefix_lower = prefix.lower()
    matches = [
        name for name in skills.list()
        if name.lower().startswith(prefix_lower)
    ]
    return sorted(matches)[:max_results]


class SkillSearchComponent:
    """Agent-plane skill search service.

    Provides keyword and fuzzy search over the skill registry to help
    agents discover relevant skills for a given task. Integrates with
    the tool_skill plugin to power skill suggestion and discovery.

    inject = ["skills", "parent"]
    """

    inject = ["skills", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        max_results = cfg.get("max_results", 10)
        min_score = cfg.get("min_score", 0.1)

        skills_registry = ctx.skills

        service = {
            "search": lambda q, **kw: search(
                q, skills_registry,
                max_results=kw.get("max_results", max_results),
                min_score=kw.get("min_score", min_score),
            ),
            "find_by_keyword": lambda kw, **opts: find_by_keyword(
                kw, skills_registry,
                max_results=opts.get("max_results", 5),
            ),
            "find_by_prefix": lambda pfx: find_by_prefix(pfx, skills_registry),
        }
        dispose = ctx.parent.register("skill_search", service)
        return dispose


component = SkillSearchComponent()