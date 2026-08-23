"""JSONL session persistence — formerly python_cordis.persistence.jsonl."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class JsonlSessionPersistence:
    """Append-only JSONL persistence for agent sessions."""

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def create(self, session_id: str) -> None:
        """Initialize a session file."""
        path = self.directory / f"{session_id}.jsonl"
        if not path.exists():
            path.touch()

    def append(self, session_id: str, entry: dict[str, Any]) -> None:
        path = self.directory / f"{session_id}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def load(self, session_id: str) -> list[dict[str, Any]]:
        path = self.directory / f"{session_id}.jsonl"
        if not path.exists():
            return []
        entries = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    entries.append(json.loads(line))
        return entries

    def list_sessions(self) -> list[str]:
        return [p.stem for p in self.directory.glob("*.jsonl")]
