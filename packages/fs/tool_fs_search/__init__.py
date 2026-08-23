"""Agent tool: filesystem search (glob and grep).

Registered as tools: glob_search, grep_search.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


class ToolFsSearchComponent:
    inject = ["tools", "sandbox"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        sandbox = ctx.sandbox

        def glob_search(pattern: str, path: str = ".", **kwargs: Any) -> dict[str, Any]:
            try:
                base = Path(sandbox.workspace) / path
                results = sorted(
                    str(p.relative_to(sandbox.workspace))
                    for p in base.rglob(pattern)
                    if not any(part.startswith(".") for part in p.parts)
                )
                return {"matches": results[:200], "count": len(results)}
            except Exception as exc:
                return {"error": str(exc)}

        def grep_search(pattern: str, path: str = ".", glob: str = "*", **kwargs: Any) -> dict[str, Any]:
            try:
                base = Path(sandbox.workspace) / path
                compiled = re.compile(pattern)
                results: list[dict[str, Any]] = []
                for fpath in base.rglob(glob):
                    if fpath.is_file() and not any(part.startswith(".") for part in fpath.parts):
                        try:
                            content = fpath.read_text(encoding="utf-8")
                        except Exception:
                            continue
                        for i, line in enumerate(content.splitlines(), 1):
                            if compiled.search(line):
                                results.append({
                                    "file": str(fpath.relative_to(sandbox.workspace)),
                                    "line": i, "content": line[:200],
                                })
                                if len(results) >= 200:
                                    break
                        if len(results) >= 200:
                            break
                return {"matches": results, "count": len(results)}
            except Exception as exc:
                return {"error": str(exc)}

        disposers = [
            ctx.tools.register("glob_search", glob_search),
            ctx.tools.register("grep_search", grep_search),
        ]

        def dispose() -> None:
            for d in disposers:
                d()

        return dispose


component = ToolFsSearchComponent()