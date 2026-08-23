"""Agent loop driver — formerly knot_harness.agent.loop."""
from __future__ import annotations

import inspect
import json
from typing import Any

from knot_harness.packages.llm.llm.adapter import (
    KIND_FAILURE,
    KIND_TEXT,
    KIND_TOOL_CALL,
)


class Agent:
    """Core agent that drives the LLM + tools loop."""

    def __init__(
        self,
        llm: Any = None,
        tools: Any = None,
        session: Any = None,
        hooks: Any = None,
        max_steps: int = 30,
        name: str = "knot",
    ) -> None:
        self.llm = llm
        self.tools = tools
        self._session = session
        self._hooks = hooks
        self.max_steps = max_steps
        self.name = name
        self._messages: list[dict] = []
        self._system_prompt: str = ""

    def send(self, message: dict, kind: str = "") -> None:
        """Send a message to the agent for processing."""
        self._messages.append(message)
        if self._session is not None and message.get("role") == "user":
            self._session.append("user/message", {"content": message.get("content", "")})

    def run(self) -> str:
        """Run the agent loop. Returns a reason string when done."""
        if self.llm is None:
            return "error: no LLM adapter configured"

        if self._session is not None:
            self._session.clear_events()

        for step in range(self.max_steps):
            turn_num = step + 1
            # 1. Build messages for this turn
            messages = self._build_messages()

            # 2. Fire agent_pre_llm waterfall hook
            if self._hooks is not None:
                self._hooks.waterfall(
                    "agent_pre_llm",
                    messages=messages,
                    system_prompt=self._system_prompt,
                )

            # 3. Build tool schemas
            tool_schemas = self._build_tool_schemas()

            # 4. Call LLM and process stream events
            text_parts: list[str] = []
            tool_calls: list[dict[str, Any]] = []
            stream_error: str | None = None

            stream_kwargs: dict[str, Any] = {}
            if tool_schemas:
                stream_kwargs["tools"] = tool_schemas

            for event in self.llm.stream(messages, **stream_kwargs):
                # Fire llm_event hook for streaming subscribers
                if self._hooks is not None:
                    self._hooks.waterfall("llm_event", event=event)

                if event.kind == KIND_TEXT:
                    text = str(event.data)
                    text_parts.append(text)
                    if self._session is not None:
                        self._session.append("assistant/chunk", {"text": text})

                elif event.kind == KIND_TOOL_CALL:
                    tool_calls.append(dict(event.data))

                elif event.kind == KIND_FAILURE:
                    stream_error = str(event.data.get("error", "unknown LLM error"))
                    break

            if stream_error is not None:
                if self._hooks is not None:
                    self._hooks.emit("agent_turn_end", reason=stream_error)
                return stream_error

            # 5. Build and store assistant message
            assistant_content = self._build_assistant_content(text_parts, tool_calls)
            self._messages.append({"role": "assistant", "content": assistant_content})

            if self._session is not None:
                self._session.append("assistant/message", {
                    "content": "".join(text_parts),
                    "tool_calls": tool_calls,
                })

            # 6. Fire agent_post_llm waterfall hook
            if self._hooks is not None:
                self._hooks.waterfall(
                    "agent_post_llm",
                    assistant_messages=[{"role": "assistant", "content": assistant_content}],
                    tool_use_blocks=tool_calls,
                )

            # 7. If no tool calls, turn is complete
            if not tool_calls:
                if self._session is not None:
                    self._session.append("turn/end", {"turn_number": turn_num})
                if self._hooks is not None:
                    self._hooks.emit("agent_turn_end", reason="completed")
                return "completed"

            # 8. Execute each tool call
            for tc in tool_calls:
                # Fire agent_pre_tool waterfall hook
                if self._hooks is not None:
                    self._hooks.waterfall("agent_pre_tool", tool_use_blocks=[tc])

                # Execute the tool
                result = self._execute_tool(tc)

                # Fire agent_post_tool waterfall hook
                if self._hooks is not None:
                    self._hooks.waterfall("agent_post_tool", tool_results=[result])

                # Emit session event
                if self._session is not None:
                    self._session.append("tool/result", {
                        "id": tc.get("id", ""),
                        "name": tc.get("tool", ""),
                        "input": tc.get("args", ""),
                        "output": result.get("content", ""),
                        "is_error": result.get("is_error", False),
                        "error": result.get("content") if result.get("is_error") else None,
                    })

                # Append tool result to messages
                self._messages.append({
                    "role": "user",
                    "content": [{
                        "type": "tool_result",
                        "tool_use_id": tc.get("id", ""),
                        "content": result.get("content", ""),
                        "is_error": result.get("is_error", False),
                    }],
                })

            # 9. Fire agent_turn_end
            if self._session is not None:
                self._session.append("turn/end", {"turn_number": turn_num})
            if self._hooks is not None:
                self._hooks.emit("agent_turn_end", reason="tool_use")

        return "max_steps"

    # ── helpers ──

    def _build_messages(self) -> list[dict[str, Any]]:
        """Build the message list for the LLM call."""
        messages: list[dict[str, Any]] = []
        if self._system_prompt:
            messages.append({"role": "system", "content": self._system_prompt})
        messages.extend(self._messages)
        return messages

    def _build_tool_schemas(self) -> list[dict[str, Any]]:
        """Build Anthropic-compatible tool schemas from the tool registry."""
        if self.tools is None:
            return []
        schemas: list[dict[str, Any]] = []
        for name in self.tools.list():
            tool_fn = self.tools.get(name)
            if tool_fn is None:
                continue
            try:
                sig = inspect.signature(tool_fn)
            except (ValueError, TypeError):
                continue

            properties: dict[str, Any] = {}
            required: list[str] = []
            for param_name, param in sig.parameters.items():
                if param_name in ("self", "kwargs", "args"):
                    continue
                if param.kind in (param.VAR_KEYWORD, param.VAR_POSITIONAL):
                    continue

                prop: dict[str, Any] = {}
                if param.annotation is not inspect.Parameter.empty:
                    if param.annotation is str:
                        prop["type"] = "string"
                    elif param.annotation is int:
                        prop["type"] = "integer"
                    elif param.annotation is bool:
                        prop["type"] = "boolean"
                    elif param.annotation is float:
                        prop["type"] = "number"
                    else:
                        prop["type"] = "string"
                else:
                    prop["type"] = "string"

                if param.default is inspect.Parameter.empty:
                    required.append(param_name)
                else:
                    prop["default"] = param.default

                properties[param_name] = prop

            description = getattr(tool_fn, "__description__", None) or (
                tool_fn.__doc__.strip() if tool_fn.__doc__ else f"Execute {name}"
            )

            schemas.append({
                "name": name,
                "description": description,
                "input_schema": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                },
            })
        return schemas

    def _build_assistant_content(
        self,
        text_parts: list[str],
        tool_calls: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Build the content blocks for an assistant message."""
        blocks: list[dict[str, Any]] = []
        text = "".join(text_parts)
        if text:
            blocks.append({"type": "text", "text": text})
        for tc in tool_calls:
            args = tc.get("args", "{}")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except (json.JSONDecodeError, TypeError):
                    args = {}
            blocks.append({
                "type": "tool_use",
                "id": tc.get("id", ""),
                "name": tc.get("tool", ""),
                "input": args,
            })
        return blocks

    def _execute_tool(self, tc: dict[str, Any]) -> dict[str, Any]:
        """Execute a single tool call. Returns a result dict with 'content' and 'is_error'."""
        tool_name = tc.get("tool", "")
        args_raw = tc.get("args", "{}")

        if isinstance(args_raw, str):
            try:
                args = json.loads(args_raw)
            except (json.JSONDecodeError, TypeError):
                args = {}
        elif isinstance(args_raw, dict):
            args = dict(args_raw)
        else:
            args = {}

        if self.tools is None:
            return {"content": f"Error: no tool registry available", "is_error": True}

        tool_fn = self.tools.get(tool_name)
        if tool_fn is None:
            return {"content": f"Error: tool '{tool_name}' not found", "is_error": True}

        try:
            result = tool_fn(**args)
            content = json.dumps(result) if not isinstance(result, str) else result
            return {"content": content, "is_error": False}
        except Exception as exc:
            return {"content": f"Error: {exc}", "is_error": True}