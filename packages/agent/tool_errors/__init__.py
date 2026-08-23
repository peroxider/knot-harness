"""Tool error hierarchy — ported from ``clawcodex_ext/tool_system/errors.py``.

Provides a standard exception taxonomy for tool execution failures so
callers can catch specific categories (input, permission, execution) rather
than generic ``Exception``.

Registered as ``ctx.tool_errors`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Any


class ToolError(Exception):
    """Base class for all tool-related errors."""


class ToolInputError(ToolError):
    """The tool's input arguments are invalid."""


class ToolPermissionError(ToolError):
    """The tool was denied by the permission system."""


class ToolExecutionError(ToolError):
    """The tool failed during execution (runtime error)."""


class ToolErrorsComponent:
    """Agent-plane tool error taxonomy service.

    Provides ``ToolError``, ``ToolInputError``, ``ToolPermissionError``,
    and ``ToolExecutionError`` for structured error handling in tool code.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "ToolError": ToolError,
            "ToolInputError": ToolInputError,
            "ToolPermissionError": ToolPermissionError,
            "ToolExecutionError": ToolExecutionError,
        }
        dispose = ctx.parent.register("tool_errors", service)
        return dispose


component = ToolErrorsComponent()