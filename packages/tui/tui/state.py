"""In-memory UI state for the knot-harness TUI.

Kept as a plain dataclass with thread-safe mutation methods. Widgets
observe state by subscribing; updates coalesce through the Textual
message pump via :class:`StateChanged`.
"""

from __future__ import annotations

import itertools
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable


class FocusedDialog(str, Enum):
    """Priority-ordered set of input-owning dialogs."""

    NONE = "none"
    PROMPT = "prompt"


_PRIORITY: list[FocusedDialog] = [
    FocusedDialog.PROMPT,
]


def priority_of(dialog: FocusedDialog) -> int:
    try:
        return _PRIORITY.index(dialog)
    except ValueError:
        return -1


@dataclass
class AppState:
    """Observable UI state shared across screens, widgets, and the bridge."""

    model: str = ""
    provider: str = ""
    is_thinking: bool = False
    verb: str = "Ready"
    verb_started_at: float = 0.0
    turn_count: int = 0
    streaming_text: str = ""
    focused_dialog: FocusedDialog = FocusedDialog.PROMPT
    usage: dict[str, int] = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0})
    last_error: str | None = None
    _subscribers: list[Callable[[], None]] = field(default_factory=list, repr=False, compare=False)
    _lock: threading.RLock = field(default_factory=threading.RLock, repr=False, compare=False)

    # ---- focus ----
    def recompute_focus(self) -> FocusedDialog:
        with self._lock:
            self.focused_dialog = FocusedDialog.PROMPT
            return self.focused_dialog

    # ---- streaming text ----
    def append_streaming_text(self, chunk: str) -> None:
        if not chunk:
            return
        with self._lock:
            self.streaming_text += chunk
        self._notify()

    def clear_streaming_text(self) -> None:
        with self._lock:
            self.streaming_text = ""
        self._notify()

    # ---- thinking / verb ----
    def set_thinking(self, thinking: bool, verb: str = "") -> None:
        with self._lock:
            self.is_thinking = thinking
            if thinking:
                self.verb = verb or "Thinking..."
                self.verb_started_at = time.time()
            else:
                self.verb = "Ready"
                self.verb_started_at = 0.0
        self._notify()

    # ---- subscription ----
    def subscribe(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._subscribers.append(cb)

        def _unsub() -> None:
            try:
                self._subscribers.remove(cb)
            except ValueError:
                pass

        return _unsub

    def _notify(self) -> None:
        for cb in list(self._subscribers):
            try:
                cb()
            except Exception:
                continue