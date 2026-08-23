"""Bundled skills — built-in skill definitions for common agent workflows.

Provides a curated set of built-in skills (commit, review, plan, simplify)
that register with the skill registry on startup. Each skill includes a
name, description, invocation prompt, and argument hint.

Registered as ``ctx.bundled_skills`` on the Agent plane.

inject = ["skills", "parent"]
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from knot_harness.packages.skill.skill import SkillDefinition


@dataclass
class BundledSkillDefinition:
    """A built-in skill definition.

    Attributes:
        name: Unique skill name (e.g. "commit", "review-pr").
        description: One-line description shown in skill listings.
        prompt: The system prompt content injected when the skill is invoked.
        argument_hint: Hint for required arguments (e.g. "-m 'message'").
        when_to_use: Guidance for the agent on when to invoke this skill.
        aliases: Alternative names that trigger this skill.
    """

    name: str
    description: str
    prompt: str
    argument_hint: str | None = None
    when_to_use: str | None = None
    aliases: list[str] = field(default_factory=list)


# ── Bundled skill definitions ──

COMMIT_SKILL = BundledSkillDefinition(
    name="commit",
    description="Create a well-formatted git commit with conventional commit message",
    argument_hint="-m 'commit message'",
    when_to_use="After completing a logical chunk of work that should be committed",
    aliases=["/commit"],
    prompt="""You are creating a git commit. Follow these steps:

1. Run `git status` to see all untracked files.
2. Run `git diff` to see staged and unstaged changes.
3. Run `git log` to see recent commit messages for style reference.
4. Analyze all changes and draft a concise (1-2 sentences) commit message.
5. Add relevant files to staging and create the commit.

IMPORTANT:
- Never commit files with secrets (.env, credentials.json, etc.)
- Only create commits when the user explicitly asks
- Use conventional commit format: type(scope): description
- Types: feat, fix, refactor, test, docs, chore""",
)

REVIEW_PR_SKILL = BundledSkillDefinition(
    name="review-pr",
    description="Review a pull request for code quality, bugs, and best practices",
    argument_hint="[PR number or URL]",
    when_to_use="When the user asks to review a PR or check code quality",
    aliases=["/review-pr", "review"],
    prompt="""You are reviewing a pull request. Follow these steps:

1. Fetch the PR details using `gh pr view` or the provided URL.
2. Run `gh pr diff` to see all changes.
3. Analyze changes for:
   - Logic errors and bugs
   - Security vulnerabilities
   - Code quality and maintainability
   - Test coverage adequacy
   - Adherence to project conventions
4. Provide a structured review with:
   - Summary of changes
   - Critical issues (must fix)
   - Suggestions (nice to have)
   - Questions for the author""",
)

PLAN_SKILL = BundledSkillDefinition(
    name="plan",
    description="Enter plan mode to design implementation approach before writing code",
    argument_hint="[task description]",
    when_to_use="Before implementing complex features, refactoring, or multi-file changes",
    aliases=["/plan"],
    prompt="""You are in plan mode. Follow these steps:

1. Understand the user's goal thoroughly.
2. Explore the codebase to understand existing patterns.
3. Design an implementation approach.
4. Identify files to create/modify.
5. Consider edge cases and error handling.
6. Present the plan for user approval before writing any code.

Do NOT make any file changes or run destructive commands while in plan mode.
Exit plan mode only when the user approves the plan.""",
)

SIMPLIFY_SKILL = BundledSkillDefinition(
    name="simplify",
    description="Simplify and refine code for clarity while preserving functionality",
    argument_hint="[file path or code block]",
    when_to_use="After writing or modifying code that could be clearer or more maintainable",
    aliases=["/simplify", "refine"],
    prompt="""You are simplifying code for clarity, consistency, and maintainability.
Follow these principles:

1. Preserve all existing functionality — no behavioral changes.
2. Reduce unnecessary complexity — remove dead code, consolidate duplicates.
3. Improve naming — identifiers should reveal intent.
4. Follow project conventions — match existing patterns and style.
5. Remove unnecessary comments — code should be self-documenting.
6. Don't add features, error handling, or abstractions beyond what's needed.

Focus on recently modified code unless instructed otherwise.""",
)

# ── Registry ──

_BUNDLED: list[BundledSkillDefinition] = [
    COMMIT_SKILL,
    REVIEW_PR_SKILL,
    PLAN_SKILL,
    SIMPLIFY_SKILL,
]

_BY_NAME: dict[str, BundledSkillDefinition] = {s.name: s for s in _BUNDLED}


def get_bundled_skills() -> list[BundledSkillDefinition]:
    """Return all bundled skill definitions."""
    return list(_BUNDLED)


def get_bundled_skill(name: str) -> BundledSkillDefinition | None:
    """Return a bundled skill by name, or None."""
    return _BY_NAME.get(name)


def list_bundled_skill_names() -> list[str]:
    """Return the names of all bundled skills."""
    return [s.name for s in _BUNDLED]


def register_all(ctx: Any) -> int:
    """Register all bundled skills with the skill registry.

    Returns the number of skills registered.
    """
    skills = ctx.skills
    count = 0
    for skill_def in _BUNDLED:
        skill = SkillDefinition(
            name=skill_def.name,
            description=skill_def.description,
            content=skill_def.prompt,
            path=f"<bundled:{skill_def.name}>",
        )
        skills.register(skill)
        count += 1
    return count


class BundledSkillsComponent:
    """Agent-plane bundled skills service.

    Provides built-in skill definitions that register with the skill
    registry on startup. Skills include commit, review-pr, plan, and
    simplify — common agent workflows that benefit from structured prompts.

    inject = ["skills", "parent"]
    """

    inject = ["skills", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        disabled = cfg.get("disabled", [])

        # Register all non-disabled bundled skills
        count = 0
        for skill_def in _BUNDLED:
            if skill_def.name in disabled:
                continue
            skill = SkillDefinition(
                name=skill_def.name,
                description=skill_def.description,
                content=skill_def.prompt,
                path=f"<bundled:{skill_def.name}>",
            )
            ctx.skills.register(skill)
            count += 1

        service = {
            "get_bundled_skills": get_bundled_skills,
            "get_bundled_skill": get_bundled_skill,
            "list_bundled_skill_names": list_bundled_skill_names,
            "register_all": register_all,
        }
        dispose = ctx.parent.register("bundled_skills", service)
        return dispose


component = BundledSkillsComponent()