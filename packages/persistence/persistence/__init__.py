"""Host persistence: JSONL-backed session storage.

Registered as ``ctx.persistence`` on the Host plane. Uses
python-cordis JsonlSessionPersistence for atomic, append-only storage.
"""

from __future__ import annotations

import os
from typing import Any

from knot_harness.persistence.jsonl import JsonlSessionPersistence


class PersistenceService:
    """JSONL persistence provider for session event logs.

    inject = ["parent"]
    """

    inject = ["parent"]

    def __init__(self) -> None:
        self._persistence: JsonlSessionPersistence | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        directory = cfg.get("directory", os.path.join(os.getcwd(), ".knot-sessions"))
        self._persistence = JsonlSessionPersistence(directory)
        dispose = ctx.parent.register("persistence", self._persistence)
        ctx.effect(dispose)
        return dispose


component = PersistenceService()