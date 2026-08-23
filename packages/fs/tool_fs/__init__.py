"""Agent tool: filesystem read/write/edit operations.

Delegates to the sandbox filesystem. Registered as tools:
read_file, write_file, edit_file, list_dir.
"""

from __future__ import annotations

from typing import Any


class ToolFsComponent:
    inject = ["tools", "sandbox"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        sandbox = ctx.sandbox

        def read_file(path: str, **kwargs: Any) -> dict[str, Any]:
            try:
                content = sandbox.fs.read(path)
                return {"content": content, "path": path}
            except Exception as exc:
                return {"error": str(exc), "path": path}

        def write_file(path: str, content: str, **kwargs: Any) -> dict[str, Any]:
            try:
                sandbox.fs.write(path, content)
                return {"ok": True, "path": path}
            except Exception as exc:
                return {"error": str(exc), "path": path}

        def edit_file(path: str, old: str, new: str, **kwargs: Any) -> dict[str, Any]:
            try:
                changed = sandbox.fs.edit_text(path, old, new)
                return {"changed": changed, "path": path}
            except Exception as exc:
                return {"error": str(exc), "path": path}

        def list_dir(path: str = ".", **kwargs: Any) -> dict[str, Any]:
            try:
                entries = sandbox.fs.list(path)
                return {"entries": entries, "path": path}
            except Exception as exc:
                return {"error": str(exc), "path": path}

        disposers = [
            ctx.tools.register("read_file", read_file),
            ctx.tools.register("write_file", write_file),
            ctx.tools.register("edit_file", edit_file),
            ctx.tools.register("list_dir", list_dir),
        ]

        def dispose() -> None:
            for d in disposers:
                d()

        return dispose


component = ToolFsComponent()