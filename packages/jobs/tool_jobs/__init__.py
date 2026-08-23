"""Agent tool: background job management.

Registered as tool: jobs.
"""

from __future__ import annotations

from typing import Any


class ToolJobsComponent:
    inject = ["tools"]

    def __init__(self) -> None:
        self._jobs: dict[str, dict[str, Any]] = {}

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        def jobs(action: str = "list", job_id: str = "", command: str = "", **kwargs: Any) -> dict[str, Any]:
            if action == "start":
                jid = job_id or f"job-{len(self._jobs) + 1}"
                self._jobs[jid] = {"id": jid, "command": command, "status": "running"}
                return {"ok": True, "job": self._jobs[jid]}
            elif action == "stop" and job_id in self._jobs:
                self._jobs[job_id]["status"] = "stopped"
                return {"ok": True, "job": self._jobs[job_id]}
            elif action == "list":
                return {"ok": True, "jobs": list(self._jobs.values())}
            return {"ok": False, "error": f"unknown action {action!r} or missing job"}

        return ctx.tools.register("jobs", jobs)


component = ToolJobsComponent()