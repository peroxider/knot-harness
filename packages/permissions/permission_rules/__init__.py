"""Permission rule parser — ported from ``clawcodex_ext/permissions/rule_parser.py``.

Parses the ``ToolName(ruleContent)`` syntax used in permission rule strings
and provides legacy tool name aliasing for backward compatibility.

Registered as ``ctx.permission_rules`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PermissionRuleValue:
    tool_name: str
    rule_content: str | None = None


LEGACY_TOOL_NAME_ALIASES: dict[str, str] = {
    "Task": "Agent",
    "KillShell": "TaskStop",
    "AgentOutputTool": "TaskOutput",
    "BashOutputTool": "TaskOutput",
}


def normalize_legacy_tool_name(name: str) -> str:
    return LEGACY_TOOL_NAME_ALIASES.get(name, name)


def get_legacy_tool_names(canonical_name: str) -> list[str]:
    return [
        legacy
        for legacy, canonical in LEGACY_TOOL_NAME_ALIASES.items()
        if canonical == canonical_name
    ]


def escape_rule_content(content: str) -> str:
    return content.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def unescape_rule_content(content: str) -> str:
    return content.replace("\\(", "(").replace("\\)", ")").replace("\\\\", "\\")


def _find_first_unescaped_char(s: str, char: str) -> int:
    for i, c in enumerate(s):
        if c == char:
            backslash_count = 0
            j = i - 1
            while j >= 0 and s[j] == "\\":
                backslash_count += 1
                j -= 1
            if backslash_count % 2 == 0:
                return i
    return -1


def _find_last_unescaped_char(s: str, char: str) -> int:
    for i in range(len(s) - 1, -1, -1):
        if s[i] == char:
            backslash_count = 0
            j = i - 1
            while j >= 0 and s[j] == "\\":
                backslash_count += 1
                j -= 1
            if backslash_count % 2 == 0:
                return i
    return -1


def permission_rule_value_from_string(rule_string: str) -> PermissionRuleValue:
    open_paren = _find_first_unescaped_char(rule_string, "(")
    if open_paren == -1:
        return PermissionRuleValue(tool_name=normalize_legacy_tool_name(rule_string))

    close_paren = _find_last_unescaped_char(rule_string, ")")
    if close_paren == -1 or close_paren <= open_paren:
        return PermissionRuleValue(tool_name=normalize_legacy_tool_name(rule_string))

    if close_paren != len(rule_string) - 1:
        return PermissionRuleValue(tool_name=normalize_legacy_tool_name(rule_string))

    tool_name = rule_string[:open_paren]
    raw_content = rule_string[open_paren + 1 : close_paren]

    if not tool_name:
        return PermissionRuleValue(tool_name=normalize_legacy_tool_name(rule_string))

    if raw_content == "" or raw_content == "*":
        return PermissionRuleValue(tool_name=normalize_legacy_tool_name(tool_name))

    rule_content = unescape_rule_content(raw_content)
    return PermissionRuleValue(
        tool_name=normalize_legacy_tool_name(tool_name),
        rule_content=rule_content,
    )


def permission_rule_value_to_string(rule_value: PermissionRuleValue) -> str:
    if not rule_value.rule_content:
        return rule_value.tool_name
    escaped_content = escape_rule_content(rule_value.rule_content)
    return f"{rule_value.tool_name}({escaped_content})"


class PermissionRulesComponent:
    """Agent-plane permission rule parser service.

    Provides ``PermissionRuleValue``, ``normalize_legacy_tool_name``,
    ``permission_rule_value_from_string``, and ``permission_rule_value_to_string``
    for parsing and serializing permission rule strings.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "PermissionRuleValue": PermissionRuleValue,
            "LEGACY_TOOL_NAME_ALIASES": LEGACY_TOOL_NAME_ALIASES,
            "normalize_legacy_tool_name": normalize_legacy_tool_name,
            "get_legacy_tool_names": get_legacy_tool_names,
            "escape_rule_content": escape_rule_content,
            "unescape_rule_content": unescape_rule_content,
            "permission_rule_value_from_string": permission_rule_value_from_string,
            "permission_rule_value_to_string": permission_rule_value_to_string,
        }
        dispose = ctx.parent.register("permission_rules", service)
        return dispose


component = PermissionRulesComponent()