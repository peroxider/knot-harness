"""Request-time bridge from remote API messages to the knot-harness agent loop.

Adapted from clawcodex extensions/remote_api/runner.py for knot-harness.
Uses python-cordis Agent + Session + Inbox instead of clawcodex internals.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from concurrent.futures import CancelledError as FutureCancelledError
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from knot_harness.packages.agent.core import Agent, Inbox, NEXT_STEP
from knot_harness.packages.agent.core import Agent
from python_cordis.core.hook import hookimpl
from knot_harness.packages.llm.llm.adapter import (
    KIND_FAILURE,
    KIND_TEXT,
    KIND_TOOL_CALL,
    LlmAdapter,
    LlmEvent,
)
from knot_harness.packages.tools.tools.pipeline import ToolRegistry
from knot_harness.packages.session.session.types import Session, SessionStore

from ._types import (
    AssistantMessage,
    Message,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from .errors import RemoteAPIError

logger = logging.getLogger(__name__)

RemotePermissionMode = Literal["bypassPermissions", "dontAsk"]


@dataclass(frozen=True)
class RemoteRunConfig:
    workspace: Path
    provider: str | None = None
    model: str | None = None
    max_turns: int = 20
    permission_mode: RemotePermissionMode = "bypassPermissions"
    session_id: str | None = None


@dataclass
class RemoteTextDelta:
    content: str


@dataclass
class RemoteToolCall:
    tool_name: str
    params: dict[str, Any]
    tool_use_id: str | None = None


@dataclass
class RemoteToolResult:
    tool_name: str
    result: Any
    tool_use_id: str | None = None


@dataclass
class RemoteRunComplete:
    reason: str
    response_text: str = ""
    usage: dict[str, Any] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)


RemoteRunEvent = RemoteTextDelta | RemoteToolCall | RemoteToolResult | RemoteRunComplete


@dataclass
class RemoteRunResult:
    text: str
    reason: str
    usage: dict[str, Any]
    messages: list[Message]
    events: list[RemoteRunEvent]


class _StreamingAgent(Agent):
    """Agent subclass that emits streaming callbacks during model steps."""

    def __init__(
        self,
        *,
        on_text: Any = None,
        on_tool_call: Any = None,
        on_tool_result: Any = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self._on_text = on_text
        self._on_tool_call = on_tool_call
        self._on_tool_result = on_tool_result
        self._hooks.register(self)

    @hookimpl
    def llm_event(self, event: LlmEvent, next: Any) -> LlmEvent | None:
        if event.kind == KIND_TEXT and self._on_text is not None:
            self._on_text(str(event.data))
        elif event.kind == KIND_TOOL_CALL and self._on_tool_call is not None:
            self._on_tool_call(dict(event.data or {}))
        return next()


class RemoteAgentRunner:
    """Run one knot-harness query from already-normalized messages."""

    def __init__(
        self,
        config: RemoteRunConfig,
        *,
        messages: list[Message],
        instructions: str = "",
        run_id: str | None = None,
        llm: LlmAdapter | None = None,
        tools: ToolRegistry | None = None,
        sessions: SessionStore | None = None,
    ) -> None:
        self.config = config
        self.messages = list(messages)
        self.instructions = instructions
        self.run_id = run_id
        self._llm = llm
        self._tools = tools
        self._sessions = sessions

    async def run(self) -> RemoteRunResult:
        events: list[RemoteRunEvent] = []
        text_parts: list[str] = []
        complete: RemoteRunComplete | None = None
        async for event in self.stream():
            events.append(event)
            if isinstance(event, RemoteTextDelta):
                text_parts.append(event.content)
            elif isinstance(event, RemoteRunComplete):
                complete = event
        if complete is None:
            complete = RemoteRunComplete(reason="unknown", messages=list(self.messages))
        text = complete.response_text or "".join(text_parts)
        return RemoteRunResult(
            text=text,
            reason=complete.reason,
            usage=complete.usage,
            messages=complete.messages,
            events=events,
        )

    async def stream(self) -> Any:
        if self._llm is None or self._tools is None:
            raise RemoteAPIError(500, "runner is not configured with LLM/tools services")

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[RemoteRunEvent | BaseException | object] = asyncio.Queue(maxsize=256)
        done = object()
        closed = threading.Event()
        worker_finished = threading.Event()
        emitted_text = False

        def emit(event: RemoteRunEvent | BaseException | object) -> None:
            if closed.is_set():
                return
            try:
                future = asyncio.run_coroutine_threadsafe(queue.put(event), loop)
            except RuntimeError:
                return
            while not closed.is_set():
                try:
                    future.result(timeout=0.1)
                    return
                except FutureTimeoutError:
                    continue
                except (FutureCancelledError, RuntimeError):
                    return
            if not future.done():
                future.cancel()

        def on_text(chunk: str) -> None:
            nonlocal emitted_text
            if chunk:
                emitted_text = True
                emit(RemoteTextDelta(content=chunk))

        def on_tool_call(data: dict[str, Any]) -> None:
            emit(
                RemoteToolCall(
                    tool_name=str(data.get("tool", "")),
                    params=data.get("args", {}) if isinstance(data.get("args"), dict) else {},
                    tool_use_id=str(data.get("id", "")),
                )
            )

        def on_tool_result(tool_name: str, call_id: str, result: Any, is_error: bool = False) -> None:
            payload: dict[str, Any] = {
                "output": result,
                "is_error": is_error,
            }
            emit(
                RemoteToolResult(
                    tool_name=tool_name,
                    result=payload,
                    tool_use_id=call_id,
                )
            )

        def run_agent() -> None:
            try:
                session_id = self.config.session_id or f"remote_{uuid4().hex}"
                session = Session(session_id)

                # Seed the session with initial messages
                _seed_session(session, self.messages, self.instructions)

                # Create the agent with streaming callbacks
                agent = _StreamingAgent(
                    llm=self._llm,  # type: ignore[arg-type]
                    tools=self._tools,  # type: ignore[arg-type]
                    session=session,
                    max_steps=self.config.max_turns,
                    name=f"remote-api-{self.run_id or id(self)}",
                    on_text=on_text,
                    on_tool_call=on_tool_call,
                )

                # Subscribe to session for tool results
                def on_session_event(ev: Any) -> None:
                    if ev.type == "tool/result":
                        tool_name = str(ev.data.get("tool", ""))
                        call_id = str(ev.data.get("id", ""))
                        raw_result = ev.data.get("result", {})
                        is_error = False
                        if isinstance(raw_result, dict):
                            is_error = not raw_result.get("ok", True)
                        on_tool_result(tool_name, call_id, raw_result, is_error)

                session.subscribe(on_session_event)

                # Send the last user message to the inbox to start the loop
                agent.send({"role": "user", "content": "__knot_harness_remote_run__"}, NEXT_STEP)
                reason = agent.run()

                if not emitted_text:
                    # Extract any assistant response from the session
                    for msg in session.derive_messages():
                        if msg.get("role") == "assistant":
                            content = str(msg.get("content", ""))
                            if content:
                                emit(RemoteTextDelta(content=content))

                emit(
                    RemoteRunComplete(
                        reason="success" if reason == "completed" else reason,
                        response_text="",
                        usage={},
                        messages=list(self.messages),
                    )
                )
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
                emit(RemoteAPIError(500, f"agent run failed: exit_code={code}"))
            except RemoteAPIError as exc:
                emit(exc)
            except Exception as exc:
                emit(RemoteAPIError(500, f"agent run failed: {exc}"))

        worker = threading.Thread(
            target=run_agent,
            daemon=True,
            name=f"remote-api-agent-{self.run_id or id(self)}",
        )
        worker.start()
        try:
            while True:
                event = await queue.get()
                if event is done:
                    break
                if isinstance(event, BaseException):
                    raise event
                yield event
        finally:
            closed.set()
            if not worker_finished.is_set():
                for _ in range(20):
                    if worker_finished.is_set():
                        break
                    time.sleep(0.05)
                if not worker_finished.is_set():
                    logger.warning(
                        "remote API agent worker did not stop promptly: run_id=%s",
                        self.run_id,
                    )


def _seed_session(
    session: Session,
    messages: list[Message],
    instructions: str = "",
) -> None:
    """Append initial normalized messages as surface events on the session."""
    for msg in messages:
        if isinstance(msg, UserMessage):
            if msg.origin == "tool_result":
                content = msg.content
                if isinstance(content, list):
                    for block in content:
                        if isinstance(block, ToolResultBlock):
                            session.append(
                                "tool/result",
                                {
                                    "id": block.tool_use_id,
                                    "tool": "",
                                    "result": block.content,
                                },
                                surface_op="tool",
                            )
                continue

            text = _content_to_text(msg.content)
            if text:
                session.append(
                    "user/message",
                    {"content": text},
                    surface_op="user",
                )
        elif isinstance(msg, AssistantMessage):
            data: dict[str, Any] = {"content": _content_to_text(msg.content)}
            tool_calls = _extract_tool_calls(msg.content)
            if tool_calls:
                data["tool_calls"] = tool_calls
            session.append(
                "assistant/message",
                data,
                surface_op="assistant",
            )


def _content_to_text(content: Any) -> str:
    """Extract plain text from normalized content."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, TextBlock):
                parts.append(block.text)
            elif isinstance(block, str):
                parts.append(block)
        return "\n".join(parts)
    return str(content)


def _extract_tool_calls(content: Any) -> list[dict[str, Any]]:
    """Extract tool calls in python-cordis format from AssistantMessage content."""
    if not isinstance(content, list):
        return []
    calls: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, ToolUseBlock):
            calls.append({
                "id": block.id,
                "tool": block.name,
                "args": block.input,
            })
    return calls