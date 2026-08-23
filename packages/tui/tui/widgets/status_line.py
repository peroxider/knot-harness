"""Status line widget for the knot-harness TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.widgets import Static

from ..state import AppState


class StatusLine(Horizontal):
    """Bottom status bar showing model, turn count, and thinking state."""

    def __init__(self, app_state: AppState) -> None:
        super().__init__()
        self._state = app_state
        self._state.subscribe(self._refresh)

    def compose(self) -> ComposeResult:
        yield Static("", id="status-model")
        yield Static("", id="status-verb")
        yield Static("", id="status-turns")

    def on_mount(self) -> None:
        self._refresh()

    def _refresh(self) -> None:
        try:
            model_label = self.query_one("#status-model", Static)
            model_label.update(f" {self._state.model or 'knot'} ")
        except Exception:
            pass
        try:
            verb_label = self.query_one("#status-verb", Static)
            if self._state.is_thinking:
                verb_label.update(" ● thinking... ")
            else:
                verb_label.update(f" {self._state.verb} ")
        except Exception:
            pass
        try:
            turns_label = self.query_one("#status-turns", Static)
            turns_label.update(f" turns: {self._state.turn_count} ")
        except Exception:
            pass