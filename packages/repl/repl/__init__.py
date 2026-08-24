"""Rich-based REPL for knot-harness.

Provides a 1:1 visual conversion of the clawcodex Ink/React REPL using
Python's ``rich`` library. Features:

- Markdown rendering with syntax-highlighted code blocks
- Live streaming display during agent thinking
- Colored tool results and status indicators
- Slash commands: /quit, /help, /clear, /history
- Token usage display at end of turn

inject = ["parent", "cmdline_args"]
"""

from __future__ import annotations

import threading
import time
from typing import Any

try:
    from rich.console import Console, Group
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.live import Live
    from rich.text import Text
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

try:
    from knot_harness.packages.agent.format_utils import (
        format_duration,
        format_tokens,
    )
    HAS_FORMAT_UTILS = True
except ImportError:
    HAS_FORMAT_UTILS = False
    def format_duration(ms: float) -> str:
        if ms < 60_000:
            return f"{int(ms / 1000)}s"
        return f"{int(ms / 60_000)}m {int((ms % 60_000) / 1000)}s"
    def format_tokens(n: int) -> str:
        if n < 1000:
            return str(n)
        return f"{n / 1000:.1f}k".replace(".0k", "k")


class RichRepl:
    """Rich-based interactive REPL component.

    Registers a ``run_repl(agent)`` function on the parent context.
    Falls back to basic print/input if rich is not installed.

    inject = ["parent", "cmdline_args"]
    """

    inject: list[str] = ["parent", "cmdline_args"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        if not HAS_RICH:
            def _fallback(agent: Any, session: Any = None,
                          model: str = "", provider: str = "") -> None:
                print("[repl] rich not installed — pip install rich")
            dispose = ctx.parent.register("repl", _fallback)
            return dispose

        console = Console()

        def run_repl(agent: Any, session: Any = None,
                     model: str = "", provider: str = "",
                     workspace_root: str = "") -> None:
            self._run(console, agent, session, model=model, provider=provider,
                      workspace_root=workspace_root)

        # Register on parent (host) context so runner can access them
        ctx.parent.register("repl_console", console)

        dispose = ctx.parent.register("repl", run_repl)
        return dispose

    # ── REPL loop ──

    def _run(self, console: Console, agent: Any, session: Any,
             model: str = "", provider: str = "",
             workspace_root: str = "") -> None:
        """Main interactive REPL loop."""
        self._console = console
        self._agent = agent
        self._session = session or getattr(agent, "_session", None)
        self._model = model
        self._provider = provider
        self._workspace_root = workspace_root
        self._streaming_text: str = ""
        self._streaming_lock = threading.Lock()
        self._unsub: Any = None

        self._print_banner(console)

        while True:
            try:
                console.print(Text("> ", style="bold green"), end="")
                user_input = input()
            except (KeyboardInterrupt, EOFError):
                console.print("\nExiting.", style="dim")
                break

            stripped = user_input.strip()

            if stripped == "/quit":
                break
            if stripped == "/help":
                self._print_help(console)
                continue
            if stripped == "/clear":
                self._clear(console)
                continue
            if stripped == "/history":
                self._print_history(console)
                continue
            if not stripped:
                continue

            self._process_prompt(console, stripped)

    # ── banner / help ──

    def _print_banner(self, console: Console) -> None:
        subtitle = "cordis-based agent"
        if self._model:
            subtitle += f"  |  [dim]{self._model}[/]"
        if self._provider:
            subtitle += f"  |  [dim]{self._provider}[/]"
        if self._workspace_root:
            subtitle += f"  |  [dim]{self._workspace_root}[/]"
        banner = Panel(
            "[bold]knot-harness interactive mode[/]",
            subtitle=subtitle,
            box=box.ROUNDED,
            border_style="blue",
        )
        console.print(banner)
        console.print(
            "  [dim]/quit[/]    Exit the REPL\n"
            "  [dim]/help[/]    Show this help\n"
            "  [dim]/clear[/]   Clear conversation history\n"
            "  [dim]/history[/] Show session event count\n"
        )

    def _print_help(self, console: Console) -> None:
        console.print(
            "\n[bold]Commands:[/]\n"
            "  [dim]/quit[/]    — Exit the REPL\n"
            "  [dim]/help[/]    — Show this help\n"
            "  [dim]/clear[/]   — Clear conversation history\n"
            "  [dim]/history[/] — Show session event count\n"
        )

    def _clear(self, console: Console) -> None:
        if self._session is not None:
            self._session.clear_events()
        self._agent._messages.clear()
        console.print("[dim]Conversation cleared.[/]")

    def _print_history(self, console: Console) -> None:
        if self._session is not None:
            events = self._session.events()
            console.print(f"Session events: [bold]{len(events)}[/]")
            turn_count = sum(1 for e in events if e.type == "turn/end")
            console.print(f"Turns completed: [bold]{turn_count}[/]")
        else:
            console.print("[dim]No session available.[/]")

    # ── prompt processing ──

    def _process_prompt(self, console: Console, text: str) -> None:
        """Submit a prompt and display the agent response with live streaming."""
        self._streaming_text = ""
        streaming_output: list[str] = [""]
        tool_results: list[dict[str, Any]] = []
        usage_data: dict[str, int] = {}
        status_done = threading.Event()
        start_time = time.time()

        def on_event(event: Any) -> None:
            etype = event.type
            if etype == "assistant/chunk":
                chunk = event.data.get("text", "")
                with self._streaming_lock:
                    self._streaming_text += chunk
                    streaming_output[0] = self._streaming_text
            elif etype == "tool/result":
                name = event.data.get("name", "unknown")
                is_error = event.data.get("is_error", False)
                tool_results.append({"name": name, "is_error": is_error})
            elif etype == "assistant/message":
                data = event.data or {}
                if "usage" in data:
                    usage_data.update(data["usage"])
                for k in ("input_tokens", "output_tokens"):
                    if k in data:
                        usage_data[k] = data[k]

        if self._session is not None:
            self._unsub = self._session.subscribe(on_event)

        try:
            self._agent.send({"role": "user", "content": text})
            console.print()  # blank line before response

            with Live(
                self._render_live("", []),
                console=console,
                refresh_per_second=10,
                transient=False,
            ) as live:
                def _update_live() -> None:
                    while not status_done.is_set():
                        try:
                            live.update(
                                self._render_live(streaming_output[0], tool_results)
                            )
                        except Exception:
                            break
                        status_done.wait(0.1)

                updater = threading.Thread(target=_update_live, daemon=True)
                updater.start()

                reason = self._agent.run()
                status_done.set()
                updater.join(timeout=1.0)

                # Final render of the complete response
                final_text = streaming_output[0]
                live.update(self._render_live(final_text, tool_results, final=True))

            # Print completion status with duration and token info
            elapsed_ms = (time.time() - start_time) * 1000
            status_parts = [f"[{reason}]"]
            if elapsed_ms > 0:
                status_parts.append(f"({format_duration(elapsed_ms)})")
            inp = usage_data.get("input_tokens", 0)
            out = usage_data.get("output_tokens", 0)
            if inp or out:
                status_parts.append(
                    f"[in:{format_tokens(inp)} out:{format_tokens(out)}]"
                )
            console.print(Text(" ".join(status_parts), style="dim"))

            # Print tool results summary
            if tool_results:
                for tr in tool_results:
                    if tr["is_error"]:
                        console.print(Text(f"  ✗ {tr['name']} failed", style="red"))
                    else:
                        console.print(Text(f"  ✓ {tr['name']}", style="green"))

            console.print()  # trailing blank line

        finally:
            if self._unsub is not None:
                self._unsub()
                self._unsub = None

    def _render_live(
        self,
        text: str,
        tool_results: list[dict[str, Any]],
        final: bool = False,
    ) -> Any:
        """Build the rich renderable for live display.

        When text contains markdown (code fences), renders as Markdown.
        Otherwise renders as plain text with rich markup.
        """
        # Main content: render markdown if code fences present
        if "```" in text:
            content = Markdown(text, code_theme="monokai")
        elif text.strip():
            content = Text(text)
        else:
            content = Text("Thinking...", style="dim italic")

        if tool_results and final:
            tool_text = Text()
            for i, tr in enumerate(tool_results):
                if i > 0:
                    tool_text.append("\n")
                if tr["is_error"]:
                    tool_text.append(f"  ✗ {tr['name']} failed", style="red")
                else:
                    tool_text.append(f"  ✓ {tr['name']}", style="green")
            return Group(content, tool_text)

        return content


component = RichRepl()