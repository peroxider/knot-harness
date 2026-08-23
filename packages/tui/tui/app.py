"""Textual App subclass for the knot-harness TUI.

Owns the AgentBridge, AppState, and REPL screen. The app is the root
of the TUI widget tree and handles top-level keybindings.
"""

from __future__ import annotations

from typing import Any

from textual.app import App

from knot_harness.packages.agent.core import Agent
from knot_harness.packages.session.session.types import Session

from .agent_bridge import AgentBridge
from .messages import CancelRequested, ExitRequested, StateChanged
from .screens.repl import REPLScreen
from .state import AppState


class KnotTUI(App):
    """Top-level Textual application for knot-harness."""

    TITLE = "knot-harness"
    SUB_TITLE = "cordis-based agent"

    BINDINGS = [
        ("ctrl+c", "cancel_or_quit", "Cancel / Quit"),
        ("ctrl+l", "clear_screen", "Clear"),
        ("escape", "focus_input", "Focus Input"),
    ]

    def __init__(
        self,
        *,
        agent: Agent,
        session: Session,
        model: str = "",
        provider: str = "",
        workspace_root: str = "",
    ) -> None:
        super().__init__()
        self._agent = agent
        self._session = session
        self._model = model
        self._provider = provider
        self._workspace_root = workspace_root
        self.app_state = AppState(
            model=model,
            provider=provider,
        )
        self._bridge: AgentBridge | None = None
        self._last_ctrl_c: float = 0.0

    def on_mount(self) -> None:
        """Called when the app is mounted. Build the bridge and push REPL."""
        self._bridge = AgentBridge(
            post_message=self._post_to_screen,
            agent=self._agent,
            session=self._session,
            app_state=self.app_state,
        )
        self.app_state.subscribe(lambda: self._post_to_screen(
            StateChanged(hints=("state",))
        ))
        self.push_screen(REPLScreen(
            bridge=self._bridge,
            app_state=self.app_state,
            model=self._model,
            provider=self._provider,
            workspace_root=self._workspace_root,
        ))

    def _post_to_screen(self, message: Any) -> None:
        """Thread-safe message posting to the active screen."""
        try:
            if hasattr(self, "screen") and self.screen is not None:
                self.post_message(message)
        except Exception:
            pass

    def action_cancel_or_quit(self) -> None:
        """Ctrl+C: cancel in-flight agent run, or double-press to quit."""
        if self._bridge and self._bridge.busy:
            self._bridge.cancel()
            return

        import time
        now = time.time()
        if now - self._last_ctrl_c < 0.8:
            self.exit()
        else:
            self._last_ctrl_c = now
            self._post_to_screen(ExitRequested(source="ctrl-c"))

    def action_clear_screen(self) -> None:
        """Clear the transcript and session events."""
        if self._session is not None:
            self._session.clear_events()
        self._agent._messages.clear()
        self._post_to_screen(StateChanged(hints=("transcript",)))

    def action_focus_input(self) -> None:
        """Focus the prompt input widget."""
        try:
            from .widgets.prompt_input import PromptInput
            self.query_one(PromptInput).focus()
        except Exception:
            pass