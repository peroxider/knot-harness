"""Environment-variable helpers — ported from ``clawcodex_ext/utils/env.py``.

Mirrors ``typescript/src/utils/envUtils.ts``. Provides ``is_env_truthy`` as
the canonical boolean env-var checker.

The truthy set matches the TS spirit (``"1"``, ``"true"``, ``"yes"``, ``"on"``,
case-insensitive after stripping). Using a constant frozenset gives O(1)
lookup and pins the set to exactly these values.

Registered as ``ctx.env_utils`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import os
from typing import Any, Final

_TRUTHY_VALUES: Final[frozenset[str]] = frozenset({"1", "true", "yes", "on"})


def is_env_truthy(name: str) -> bool:
    """Return True iff ``os.environ[name]`` is set to a truthy value.

    Mirrors ``isEnvTruthy`` in ``typescript/src/utils/envUtils.ts``.
    Unset / empty / whitespace-only values are False; the canonical
    accepted truthy strings are ``"1"``, ``"true"``, ``"yes"``, ``"on"``
    after lowercasing and stripping.
    """
    raw = os.environ.get(name)
    if raw is None:
        return False
    return raw.strip().lower() in _TRUTHY_VALUES


class EnvUtilsComponent:
    """Agent-plane environment utility service.

    Provides ``is_env_truthy`` for checking boolean environment variables.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "is_env_truthy": is_env_truthy,
        }
        dispose = ctx.parent.register("env_utils", service)
        return dispose


component = EnvUtilsComponent()