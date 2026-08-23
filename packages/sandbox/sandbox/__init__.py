"""Host sandbox service: isolates agent operations within a workspace directory.

Provides a SandboxFS-backed filesystem capability and optional process
sandboxing. Registered as ``ctx.sandbox`` on the Host plane.
"""

from __future__ import annotations

import os
from typing import Any

from knot_harness.packages.sandbox.sandbox.fs import SandboxFS


class SandboxService:
    """Process-level sandbox confining filesystem operations to a workspace root.

    inject = ["hooks", "parent"]  -- optionally register approval hooks
    """

    inject = ["hooks", "parent"]

    def __init__(self) -> None:
        self.workspace = os.getcwd()
        self._fs = SandboxFS(root=self.workspace)

    @property
    def fs(self) -> SandboxFS:
        return self._fs

    def resolve(self, path: str) -> str:
        """Resolve a path relative to the workspace root."""
        return str(self._fs._guard(path))

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        workspace = cfg.get("workspace", os.getcwd())
        self.workspace = workspace
        self._fs = SandboxFS(root=workspace)
        dispose = ctx.parent.register("sandbox", self)
        ctx.effect(dispose)
        return dispose


component = SandboxService()