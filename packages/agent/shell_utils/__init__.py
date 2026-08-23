"""Shell utilities — ported from ``clawcodex_ext/permissions/bash_parser/shell_quote.py``.

Provides safe shell quoting, command splitting, glob detection, and home
directory expansion. Used by the bash tool and permission system.

Registered as ``ctx.shell_utils`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import os
import re
import shlex
from typing import Any


def quote(s: str) -> str:
    """Safely quote a shell argument. Returns the argument unquoted if it
    contains only safe characters."""
    if not s:
        return "''"
    if re.match(r"^[a-zA-Z0-9._/=:@%^,+-]+$", s):
        return s
    return shlex.quote(s)


def split_command(command: str) -> list[str]:
    """Split a command string into tokens using shell lexing rules."""
    try:
        return shlex.split(command)
    except ValueError:
        return [command]


def is_glob_pattern(s: str) -> bool:
    """Return True if *s* contains unescaped glob characters."""
    return bool(re.search(r"(?<!\\)[*?[\]]", s))


def expand_home(path: str) -> str:
    """Expand ``~`` and ``~/...`` to the user's home directory."""
    if path.startswith("~/") or path == "~":
        return os.path.expanduser(path)
    return path


class ShellUtilsComponent:
    """Agent-plane shell utility service.

    Provides ``quote``, ``split_command``, ``is_glob_pattern``, and
    ``expand_home`` for shell-related tooling.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "quote": quote,
            "split_command": split_command,
            "is_glob_pattern": is_glob_pattern,
            "expand_home": expand_home,
        }
        dispose = ctx.parent.register("shell_utils", service)
        return dispose


component = ShellUtilsComponent()