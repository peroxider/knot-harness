"""Boot-plane runner: loads agent config, creates session, builds agent, and
dispatches to REPL or single-prompt mode.

This is the "app boot" equivalent of dsh's profile-boot: it reads the
launcher's cmdline_args, loads the right agent preset, wires the dual-plane
contexts, and hands control to the agent loop.

Injecting ``cmdline_args`` lets this plugin read the preset, prompt, max_steps,
and cwd that the launcher provided on the host context before the tree mounted.
"""

from __future__ import annotations

import os
import sys
from typing import Any

from python_cordis import Loader
from python_cordis.core.config import load_file


class RunnerService:
    """Orchestrates agent-plane loading and agent execution.

    inject = ["cmdline_args", "session", "agent_loop", "llm", "tools", "hooks", "tui", "parent"]
    """

    inject = ["cmdline_args", "session", "agent_loop", "llm", "tools", "hooks", "tui", "parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        args = ctx.cmdline_args

        config_dir = cfg.get(
            "config_dir",
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "config"),
        )

        # --- Load Agent configuration ---
        if args.preset == "default":
            agent_config_path = os.path.join(config_dir, "agent.cordis.yml")
        else:
            agent_config_path = os.path.join(
                config_dir, "presets", args.preset, "agent.cordis.yml"
            )

        if not os.path.exists(agent_config_path):
            print(f"Error: agent config not found: {agent_config_path}", file=sys.stderr)
            sys.exit(1)

        agent_config = load_file(agent_config_path)
        for entry in agent_config:
            if entry.get("config") is not None:
                ecfg = entry["config"]
                for key, val in ecfg.items():
                    if isinstance(val, str) and "{{cwd}}" in val:
                        ecfg[key] = val.replace("{{cwd}}", args.cwd)

        session_ctx = ctx.parent.extend()
        agent_loader = Loader(session_ctx, hooks=ctx.hooks)

        # Register agent loader on host context for HMR access
        dispose_loader_ref = ctx.parent.register("agent_loader", agent_loader)
        ctx.effect(dispose_loader_ref)

        agent_loader.start(agent_config)

        # --- Create session ---
        session = ctx.session.create()

        # --- Build agent ---
        adapter = ctx.llm.active
        agent = ctx.agent_loop.create_agent(
            llm=adapter,
            tools=ctx.tools,
            session=session,
            hooks=ctx.hooks,
            max_steps=args.max_steps,
        )

        # --- Run ---
        if args.prompt:
            # Subscribe to session events for streaming output
            def _on_cli_event(event: Any) -> None:
                if event.type == "assistant/chunk":
                    print(event.data.get("text", ""), end="", flush=True)
                elif event.type == "tool/result":
                    name = event.data.get("name", "unknown")
                    is_error = event.data.get("is_error", False)
                    if is_error:
                        print(f"\n  ⨯ {name} failed")
                    else:
                        print(f"\n  ✓ {name}")

            unsub = session.subscribe(_on_cli_event)
            try:
                agent.send({"role": "user", "content": args.prompt})
                print()  # blank line before response
                reason = agent.run()
                print(f"\n[{reason}]")
            finally:
                unsub()
        elif getattr(args, "tui", False):
            # Try to use the TUI service if available
            try:
                tui_launcher = ctx.tui
                model = getattr(adapter, "model", "")
                provider = getattr(adapter, "provider_name", "")
                tui_launcher(agent, session, model=str(model), provider=str(provider))
            except Exception as e:
                print(f"TUI not available ({e}). Falling back to plain REPL.", file=sys.stderr)
                self._run_repl(agent)
        else:
            self._run_repl(agent)

        # --- Cleanup ---
        agent_loader.stop()

        return lambda: None

    def _run_repl(self, agent: Any) -> None:
        """Run the interactive REPL with streaming responses and tool display."""
        session = agent._session

        print("╭────────────────────────────────────────────╮")
        print("│        knot-harness interactive mode       │")
        print("├────────────────────────────────────────────┤")
        print("│  /quit       Exit the REPL                 │")
        print("│  /help       Show this help                │")
        print("│  /clear      Clear conversation history    │")
        print("│  /history    Show session event count      │")
        print("╰────────────────────────────────────────────╯\n")

        def on_session_event(event: Any) -> None:
            etype = event.type
            if etype == "assistant/chunk":
                print(event.data.get("text", ""), end="", flush=True)
            elif etype == "assistant/message":
                pass  # text already streamed via chunks
            elif etype == "tool/result":
                name = event.data.get("name", "unknown")
                is_error = event.data.get("is_error", False)
                if is_error:
                    print(f"\n  ⨯ {name} failed")
                else:
                    print(f"\n  ✓ {name}")

        unsub = session.subscribe(on_session_event) if session is not None else None

        try:
            while True:
                try:
                    user_input = input("> ")
                except (KeyboardInterrupt, EOFError):
                    print("\nExiting.")
                    break

                stripped = user_input.strip()

                if stripped == "/quit":
                    break
                if stripped == "/help":
                    print("Commands: /quit, /help, /clear, /history")
                    continue
                if stripped == "/clear":
                    if session is not None:
                        session.clear_events()
                    agent._messages.clear()
                    print("Conversation cleared.")
                    continue
                if stripped == "/history":
                    if session is not None:
                        events = session.events()
                        print(f"Session events: {len(events)}")
                        turn_count = sum(1 for e in events if e.type == "turn/end")
                        print(f"Turns completed: {turn_count}")
                    continue
                if not stripped:
                    continue

                agent.send({"role": "user", "content": stripped})
                print()  # blank line before response
                reason = agent.run()

                if reason.startswith("error"):
                    print(f"\n[{reason}]")
                else:
                    print(f"\n[{reason}]\n")
        finally:
            if unsub is not None:
                unsub()


component = RunnerService()