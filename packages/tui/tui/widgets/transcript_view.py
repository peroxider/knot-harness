"""Transcript view widget for the knot-harness TUI.

Renders the conversation transcript as a scrollable list of messages.
Supports live streaming of assistant responses via chunked updates.
The terminal REPL (RichRepl) handles full markdown rendering with syntax
highlighting; the TUI relies on Textual CSS classes for styling.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.widgets import Static


class Transcript(VerticalScroll):
    """Scrollable conversation transcript with streaming support."""

    def __init__(self) -> None:
        super().__init__()
        self._message_count = 0
        self._streaming_row: Static | None = None
        self._streaming_text: str = ""

    def compose(self) -> ComposeResult:
        yield Static("knot-harness interactive mode", id="transcript-header", classes="transcript-header")

    def add_user_message(self, text: str) -> None:
        self._add_row("You", text, "user-message")

    def add_assistant_message(self, text: str) -> None:
        self._add_row("knot", text, "assistant-message")

    def add_tool_message(self, tool_name: str, output: str, is_error: bool = False) -> None:
        css_class = "tool-error" if is_error else "tool-result"
        label = f"[{tool_name}]"
        self._add_row(label, str(output), css_class)

    def add_system_notice(self, text: str) -> None:
        self._add_row("system", text, "system-notice")

    def add_status(self, text: str) -> None:
        self._add_row("", text, "status-line")

    # ── streaming support ──

    def start_streaming(self) -> None:
        """Begin a streaming assistant message."""
        self._message_count += 1
        row_id = f"msg-{self._message_count}"
        self._streaming_text = ""
        self._streaming_row = Static("", id=row_id, classes="assistant-message")
        self.mount(self._streaming_row)
        self.scroll_end(animate=False)

    def append_streaming_chunk(self, text: str) -> None:
        """Append text to the current streaming message."""
        if self._streaming_row is None:
            self.start_streaming()
        self._streaming_text += text
        self._streaming_row.update(f"[b]knot[/b]: {self._streaming_text}")
        self.scroll_end(animate=False)

    def finish_streaming(self) -> None:
        """Finalize the current streaming message and remove the raw text row.

        The streaming row is removed so that add_assistant_message() can
        add a properly markdown-rendered version without duplication.
        """
        if self._streaming_row is not None:
            self._streaming_row.remove()
        self._streaming_row = None
        self._streaming_text = ""

    def _add_row(self, label: str, content: str, css_class: str) -> None:
        self._message_count += 1
        row_id = f"msg-{self._message_count}"
        if label:
            display = f"[b]{label}[/b]: {content}"
        else:
            display = content
        row = Static(display, id=row_id, classes=css_class)
        self.mount(row)
        self.scroll_end(animate=False)