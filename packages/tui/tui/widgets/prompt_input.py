"""Prompt input widget for the knot-harness TUI."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal
from textual.message import Message
from textual.widgets import Input, Static


class PromptSubmitted(Message):
    """User submitted a prompt via the input widget."""

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text


class PromptInput(Horizontal):
    """Input bar with prompt prefix and submit-on-enter behaviour."""

    def __init__(self) -> None:
        super().__init__()
        self._history: list[str] = []
        self._history_index: int = -1

    def compose(self) -> ComposeResult:
        yield Static("> ", classes="prompt-prefix")
        yield Input(placeholder="Type a message...", id="prompt-input")

    def on_mount(self) -> None:
        inp = self.query_one("#prompt-input", Input)
        inp.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        text = event.value.strip()
        if not text:
            return
        self._history.append(text)
        self._history_index = len(self._history)
        inp = self.query_one("#prompt-input", Input)
        inp.clear()
        self.post_message(PromptSubmitted(text))

    def on_key(self, event: Any) -> None:
        """Handle up/down arrow for history navigation."""
        inp = self.query_one("#prompt-input", Input)
        if event.key == "up" and self._history:
            self._history_index = max(0, self._history_index - 1)
            inp.value = self._history[self._history_index]
            inp.action_end()
            event.prevent_default()
        elif event.key == "down" and self._history:
            self._history_index = min(len(self._history), self._history_index + 1)
            if self._history_index < len(self._history):
                inp.value = self._history[self._history_index]
            else:
                inp.value = ""
            inp.action_end()
            event.prevent_default()