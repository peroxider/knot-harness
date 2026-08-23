"""Main REPL screen for the knot-harness TUI.

Composes the transcript view, prompt input, and status line. Handles
messages from the agent bridge and dispatches user prompts.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from textual.app import ComposeResult
from textual.screen import Screen

from ..messages import (
    AgentRunFinished,
    AgentRunStarted,
    AssistantChunk,
    AssistantMessage,
    StateChanged,
    SystemNotice,
    ToolEventMessage,
)
from ..state import AppState
from ..widgets.prompt_input import PromptInput, PromptSubmitted
from ..widgets.status_line import StatusLine
from ..widgets.transcript_view import Transcript

if TYPE_CHECKING:
    from ..agent_bridge import AgentBridge


class REPLScreen(Screen):
    """Composes the interactive TUI layout."""

    DEFAULT_CSS = """
    REPLScreen {
        layout: vertical;
    }

    Transcript {
        height: 1fr;
        border: none;
    }

    .transcript-header {
        color: $text-muted;
        padding: 1;
    }

    .user-message {
        color: $text;
        padding: 0 1;
    }

    .assistant-message {
        color: $success;
        padding: 0 1;
    }

    .tool-result {
        color: $text-muted;
        padding: 0 1;
    }

    .tool-error {
        color: $error;
        padding: 0 1;
    }

    .system-notice {
        color: $warning;
        padding: 0 1;
    }

    .status-line {
        color: $text-muted;
        padding: 0 1;
    }

    PromptInput {
        height: 3;
        border: solid $primary;
        padding: 0 1;
    }

    PromptInput .prompt-prefix {
        width: 2;
        padding: 1 0;
        color: $primary;
    }

    PromptInput Input {
        width: 1fr;
    }

    StatusLine {
        height: 1;
        dock: bottom;
        background: $surface;
    }

    StatusLine Static {
        padding: 0 1;
    }
    """

    def __init__(
        self,
        *,
        bridge: AgentBridge,
        app_state: AppState,
        model: str = "",
        provider: str = "",
        workspace_root: str = "",
    ) -> None:
        super().__init__()
        self._bridge = bridge
        self._state = app_state
        self._model = model
        self._provider = provider
        self._workspace = workspace_root

    def compose(self) -> ComposeResult:
        yield Transcript()
        yield PromptInput()
        yield StatusLine(self._state)

    def on_mount(self) -> None:
        self.query_one(PromptInput).focus()

    # ---- message handlers ----

    def on_prompt_submitted(self, event: PromptSubmitted) -> None:
        transcript = self.query_one(Transcript)
        transcript.add_user_message(event.text)
        self._bridge.submit(event.text)

    def on_agent_run_started(self, event: AgentRunStarted) -> None:
        self.query_one(Transcript).start_streaming()

    def on_assistant_chunk(self, event: AssistantChunk) -> None:
        self.query_one(Transcript).append_streaming_chunk(event.text)

    def on_assistant_message(self, event: AssistantMessage) -> None:
        if event.text.strip():
            transcript = self.query_one(Transcript)
            transcript.finish_streaming()
            transcript.add_assistant_message(event.text)

    def on_tool_event_message(self, event: ToolEventMessage) -> None:
        transcript = self.query_one(Transcript)
        output = event.tool_output
        if output is None and event.error:
            output = event.error
        transcript.add_tool_message(
            event.tool_name,
            str(output)[:500] if output is not None else "",
            is_error=event.is_error,
        )

    def on_system_notice(self, event: SystemNotice) -> None:
        transcript = self.query_one(Transcript)
        transcript.add_system_notice(event.text)

    def on_agent_run_finished(self, event: AgentRunFinished) -> None:
        transcript = self.query_one(Transcript)
        if event.error:
            transcript.add_status(f"[{event.error}]")
        elif event.response_text.strip():
            transcript.add_status(f"[{event.num_turns} turns]")

    def on_state_changed(self, event: StateChanged) -> None:
        pass  # StatusLine subscribes directly to AppState