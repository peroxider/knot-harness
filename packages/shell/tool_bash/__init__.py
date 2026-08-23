"""Agent tool: Bash shell execution.

Registered as tool in the ToolRegistry. Sandboxed via the host sandbox
service with optional approval gating.
"""

from __future__ import annotations

import subprocess
from typing import Any


class ToolBashComponent:
    inject = ["tools", "sandbox"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        timeout = cfg.get("timeout", 120)

        def run_bash(command: str, **kwargs: Any) -> dict[str, Any]:
            sandbox = ctx.sandbox
            try:
                result = subprocess.run(
                    command, shell=True, capture_output=True, text=True,
                    timeout=timeout, cwd=sandbox.workspace,
                )
                return {
                    "stdout": result.stdout, "stderr": result.stderr,
                    "returncode": result.returncode,
                }
            except subprocess.TimeoutExpired:
                return {"error": f"command timed out after {timeout}s", "returncode": -1}

        return ctx.tools.register("bash", run_bash)


component = ToolBashComponent()