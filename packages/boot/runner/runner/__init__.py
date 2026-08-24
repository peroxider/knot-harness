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
import time
from typing import Any

from python_cordis import Loader
from python_cordis.core.config import load_file

from knot_harness.packages.config_expressions.config_expressions import (
    ExpressionResolver,
)
from knot_harness.packages.patch.patch import PatchEngine, PatchOptions
from knot_harness.packages.boot.startup_verify.startup_verify import (
    StartupVerifier,
)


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

        # --- Load patch overlays from --patch CLI args ---
        patch_paths = getattr(args, "patch", []) or []

        def _load_patch_overlays(paths: list[str]) -> list[PatchOptions]:
            all_patches: list[PatchOptions] = []
            for pp in paths:
                if os.path.exists(pp):
                    patch_data = load_file(pp)
                    for p in patch_data:
                        all_patches.append(PatchOptions(
                            id=p.get("id"),
                            config=dict(p.get("config")) if p.get("config") is not None else None,
                            disabled=p.get("disabled"),
                            insert=[dict(e) for e in p.get("insert")] if p.get("insert") is not None else None,
                        ))
            return all_patches

        # --- Load Agent configuration ---
        profile_name = getattr(args, "profile", None)

        if profile_name:
            # Profile-based composition: base + bundles + profile patch + overlays
            from knot_harness.packages.profile.profile import ProfileLoader

            profile_loader = ProfileLoader(config_dir)
            profile = profile_loader.load_profile(profile_name)
            overlays = _load_patch_overlays(patch_paths) if patch_paths else None
            agent_config = profile_loader.compose_with_base(profile, overlays=overlays)
        else:
            # Legacy preset-based loading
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

            # Apply --patch overlays
            if patch_paths:
                engine = PatchEngine()
                agent_config = engine.apply(agent_config, _load_patch_overlays(patch_paths))

        # Resolve template expressions in agent config
        expr_resolver = ExpressionResolver()
        expr_context = {"cwd": args.cwd, "install_dir": config_dir}
        agent_config = [
            {**entry, "config": expr_resolver.resolve_config(entry.get("config") or {}, expr_context)}
            if entry.get("config") is not None
            else entry
            for entry in agent_config
        ]

        # --- Dump config and exit if requested ---
        if getattr(args, "dump_config", False):
            import yaml

            class _LiteralDumper(yaml.Dumper):
                pass

            def _str_representer(dumper, data):
                if "\n" in data:
                    return dumper.represent_scalar(
                        "tag:yaml.org,2002:str", data, style="|"
                    )
                return dumper.represent_scalar(
                    "tag:yaml.org,2002:str", data
                )

            _LiteralDumper.add_representer(str, _str_representer)
            print(yaml.dump(agent_config, Dumper=_LiteralDumper, allow_unicode=True, sort_keys=False))
            sys.exit(0)

        session_ctx = ctx.parent.extend()
        agent_loader = Loader(session_ctx, hooks=ctx.hooks)

        # Register agent loader on host context for HMR access
        dispose_loader_ref = ctx.parent.register("agent_loader", agent_loader)
        ctx.effect(dispose_loader_ref)

        agent_loader.start(agent_config)

        # Startup verification
        if getattr(args, "verify", True):
            verifier = StartupVerifier()
            health = verifier.verify_entries_loaded(agent_loader)
            failed = [h for h in health if h.state == "failed"]
            if failed:
                print(verifier.health_report(health), file=sys.stderr)
                sys.exit(1)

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
            # Use rich console if available for colored output
            try:
                rconsole = ctx.repl_console
            except (AttributeError, KeyError):
                rconsole = None

            # Subscribe to session events for streaming output
            def _on_cli_event(event: Any) -> None:
                if event.type == "assistant/chunk":
                    print(event.data.get("text", ""), end="", flush=True)
                elif event.type == "tool/result":
                    name = event.data.get("name", "unknown")
                    is_error = event.data.get("is_error", False)
                    if rconsole is not None:
                        if is_error:
                            rconsole.print(f"  [red]✗ {name} failed[/]")
                        else:
                            rconsole.print(f"  [green]✓ {name}[/]")
                    else:
                        if is_error:
                            print(f"\n  ✗ {name} failed")
                        else:
                            print(f"\n  ✓ {name}")

            unsub = session.subscribe(_on_cli_event)
            try:
                agent.send({"role": "user", "content": args.prompt})
                if rconsole is not None:
                    rconsole.print()
                else:
                    print()  # blank line before response
                t0 = time.time()
                reason = agent.run()
                elapsed = time.time() - t0
                if rconsole is not None:
                    rconsole.print(
                        f"  [dim][{reason}] ({elapsed:.1f}s)[/]"
                    )
                else:
                    print(f"\n[{reason}] ({elapsed:.1f}s)")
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
            # Try to use rich REPL if available
            try:
                repl_fn = ctx.repl
                model = getattr(adapter, "model", "")
                provider = getattr(adapter, "provider_name", "")
                repl_fn(agent, session, model=str(model), provider=str(provider), workspace_root=str(args.cwd))
            except (AttributeError, KeyError):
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