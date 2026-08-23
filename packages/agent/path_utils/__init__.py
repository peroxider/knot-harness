"""Shared path utilities for tools — ported from ``clawcodex_ext/tool_system/utils/path_utils.py``.

Provides helpers for converting absolute paths to relative and suggesting
paths under the current working directory.

Registered as ``ctx.path_utils`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any


def to_relative_path(absolute: str, cwd: str | Path) -> str:
    """Convert an absolute path to a relative one if shorter."""
    try:
        rel = os.path.relpath(absolute, str(cwd))
    except ValueError:
        return absolute
    if len(rel) < len(absolute):
        return rel
    return absolute


def suggest_path_under_cwd(path: str, cwd: str | Path) -> str | None:
    """Suggest a corrected path if the given path looks like a relative path
    that should be under cwd."""
    name = os.path.basename(path)
    if not name:
        return None
    candidate = os.path.join(str(cwd), name)
    if os.path.exists(candidate):
        return candidate
    return None


class PathUtilsComponent:
    """Agent-plane path utility service.

    Provides ``to_relative_path`` and ``suggest_path_under_cwd`` for
    filesystem-aware tools.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "to_relative_path": to_relative_path,
            "suggest_path_under_cwd": suggest_path_under_cwd,
        }
        dispose = ctx.parent.register("path_utils", service)
        return dispose


component = PathUtilsComponent()