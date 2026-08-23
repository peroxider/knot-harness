"""Bridge between the knot-harness Agent and the Textual UI.

Runs the synchronous Agent.run() on a worker thread so it never blocks
the Textual main loop. Session events are intercepted via the session's
``subscribe`` hook and marshalled to the UI through ``App.post_message``.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from knot_harness.packages.agent.core import Agent
from knot_harness.packages.session.session.types import Session

from .messages import (
    AgentRunFinished,
    AgentRunStarted,
    AssistantChunk,
    AssistantMessage,
    StateChanged,
    SystemNotice,
    ToolEventMessage,
)
from .state import AppState


class AgentBridge:
    """Owns the agent-loop worker thread on behalf of the TUI."""

    def __init__(
        self,
        *,
        post_message: Callable[[Any], None],
        agent: Agent,
        session: Session,
        app_state: AppState,
    ) -> None:
        self._post = post_message
        self._agent = agent
        self._session = session
        self._state = app_state
        self._busy_lock = threading.Lock()
        self._busy = False
        self._idle = threading.Event()
        self._idle.set()
        self._cancel_requested = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._session_unsubscribe: Callable[[], None] | None = None

    @property
    def busy(self) -> bool:
        with self._busy_lock:
            return self._busy

    def submit(self, prompt: str) -> None:
        """Submit a user prompt and run the agent on a worker thread."""
        if self.busy:
            return

        self._cancel_requested.clear()
        with self._busy_lock:
            self._busy = True
        self._idle.clear()

        self._state.set_thinking(True)
        self._post(AgentRunStarted(prompt))
        self._post(StateChanged(hints=("thinking",)))

        # Subscribe to session events for live updates
        self._session_unsubscribe = self._session.subscribe(self._on_session_event)

        self._worker_thread = threading.Thread(
            target=self._run_agent,
            args=(prompt,),
            daemon=True,
        )
        self._worker_thread.start()

    def cancel(self) -> None:
        """Request cancellation of the in-flight agent run."""
        self._cancel_requested.set()

    def _run_agent(self, prompt: str) -> None:
        """Worker thread entry point: send prompt, run agent, collect results."""
        try:
            self._agent.send({"role": "user", "content": prompt})
            reason = self._agent.run()
            events = self._session.events()
            num_turns = sum(1 for e in events if e.type == "turn/end")
            last_assistant = ""
            for e in reversed(events):
                if e.type == "assistant/message":
                    last_assistant = e.data.get("content", "")
                    break

            self._post(AgentRunFinished(
                response_text=last_assistant,
                num_turns=num_turns,
                error=None if reason == "completed" else reason,
            ))
        except Exception as exc:
            self._post(AgentRunFinished(
                response_text="",
                num_turns=0,
                error=str(exc),
            ))
        finally:
            if self._session_unsubscribe:
                self._session_unsubscribe()
                self._session_unsubscribe = None
            self._state.set_thinking(False)
            self._post(StateChanged(hints=("thinking", "transcript")))
            with self._busy_lock:
                self._busy = False
            self._idle.set()

    def _on_session_event(self, event: Any) -> None:
        """Handle a session event from the worker thread, post to UI."""
        etype = event.type

        if etype == "assistant/message":
            content = event.data.get("content", "")
            self._state.clear_streaming_text()
            self._post(AssistantMessage(text=str(content)))
            self._post(StateChanged(hints=("transcript",)))

        elif etype == "assistant/chunk":
            text = event.data.get("text", "")
            self._state.append_streaming_text(text)
            self._post(AssistantChunk(text=text))

        elif etype == "tool/result":
            self._post(ToolEventMessage(
                kind="tool_result",
                tool_name=event.data.get("name", "unknown"),
                tool_input=event.data.get("input"),
                tool_output=event.data.get("output"),
                tool_use_id=event.data.get("id"),
                is_error=event.data.get("is_error", False),
                error=event.data.get("error"),
            ))
            self._post(StateChanged(hints=("transcript",)))

        elif etype == "system/notice":
            self._post(SystemNotice(
                text=event.data.get("text", ""),
                style=event.data.get("style", "muted"),
            ))
            self._post(StateChanged(hints=("transcript",)))