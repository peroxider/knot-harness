"""Sandbox filesystem — formerly python_cordis.seams.fs."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any


class SandboxFS:
    """Constrained filesystem view rooted at a workspace directory."""

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()

    def resolve(self, path: str | Path) -> Path:
        """Resolve a path within the sandbox root."""
        p = (self.root / path).resolve()
        if not str(p).startswith(str(self.root)):
            raise ValueError(f"Path {path} escapes sandbox root")
        return p

    def read(self, path: str | Path) -> str:
        return self.resolve(path).read_text(encoding="utf-8")

    def write(self, path: str | Path, content: str) -> None:
        p = self.resolve(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def exists(self, path: str | Path) -> bool:
        return self.resolve(path).exists()

    def list(self, path: str | Path = ".") -> list[str]:
        p = self.resolve(path)
        if not p.is_dir():
            return []
        return [str(x.relative_to(self.root)) for x in p.iterdir()]

    def delete(self, path: str | Path) -> None:
        p = self.resolve(path)
        if p.is_dir():
            shutil.rmtree(p)
        else:
            p.unlink(missing_ok=True)
