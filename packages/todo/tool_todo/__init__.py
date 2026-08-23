"""Agent tool: task/todo list management.

Registered as tool: todo_write.
"""

from __future__ import annotations

from typing import Any


class ToolTodoComponent:
    inject = ["tools"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        tasks: dict[str, dict[str, Any]] = {}

        def todo_write(action: str = "create", subject: str = "", description: str = "",
                       task_id: str = "", status: str = "pending", **kwargs: Any) -> dict[str, Any]:
            if action == "create":
                tid = f"task-{len(tasks) + 1}"
                tasks[tid] = {"id": tid, "subject": subject, "description": description, "status": "pending"}
                return {"ok": True, "task": tasks[tid]}
            elif action == "update" and task_id in tasks:
                if status:
                    tasks[task_id]["status"] = status
                if subject:
                    tasks[task_id]["subject"] = subject
                return {"ok": True, "task": tasks[task_id]}
            elif action == "list":
                return {"ok": True, "tasks": list(tasks.values())}
            return {"ok": False, "error": f"unknown action {action!r} or missing task"}

        return ctx.tools.register("todo_write", todo_write)


component = ToolTodoComponent()