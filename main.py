#!/usr/bin/env python3
"""knot-harness entry point — minimal launcher.

The core is python-cordis. Everything else — CLI parsing, REPL, agent loop,
LLM providers, tools, permissions — is a plugin loaded from declarative YAML
configuration.

This launcher parses only its own bootstrap flags, provides them on the cordis
context, and delegates to the plugin tree. The runner plugin
(``packages/boot/runner/``) reads the flags and orchestrates agent-plane
loading, session creation, and REPL dispatch.

Usage:
    python main.py                  # interactive mode
    python main.py -p "do X"        # single prompt mode
    python main.py --preset code    # use a preset agent config
"""

from __future__ import annotations

import os
import sys

from python_cordis import Context, Loader
from python_cordis.core.config import load_file


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="knot-harness: cordis-based agent")
    parser.add_argument("-p", "--prompt", help="Single prompt to run (non-interactive)")
    parser.add_argument("--preset", default="default", help="Agent preset (code, minimal, cordis)")
    parser.add_argument("--max-steps", type=int, default=30, help="Maximum agent steps")
    parser.add_argument("--cwd", default=os.getcwd(), help="Working directory")
    parser.add_argument("--tui", action="store_true", help="Use Textual TUI instead of plain REPL")
    parser.add_argument("--patch", action="append", default=[], help="Patch overlay file (can be specified multiple times)")
    parser.add_argument("--profile", default=None, help="Profile to use (overrides --preset for profile-based loading)")
    parser.add_argument("--verify", action="store_true", default=True, help="Verify startup health (default)")
    parser.add_argument("--no-verify", action="store_false", dest="verify", help="Skip startup verification")
    parser.add_argument("--dump-config", action="store_true", help="Dump resolved config as YAML and exit")
    args = parser.parse_args()

    # 1. Create Host context and provide launcher args before any plugin mounts
    host_ctx = Context()
    host_ctx.register("cmdline_args", args)
    host_ctx.register("parent", host_ctx)  # Allow child contexts to resolve ctx.parent

    # 2. Load Host configuration
    config_dir = os.path.dirname(os.path.abspath(__file__))
    host_ctx.register("install_dir", config_dir)
    host_config_path = os.path.join(config_dir, "config", "host.cordis.yml")
    host_config = load_file(host_config_path)

    # Resolve template expressions in host config
    from knot_harness.packages.config_expressions.config_expressions import (
        ExpressionResolver,
    )
    resolver = ExpressionResolver()
    context = {"cwd": args.cwd, "install_dir": config_dir}
    for entry in host_config:
        if entry.get("config") is not None:
            entry["config"] = resolver.resolve_config(entry["config"], context)

    # 3. Start the plugin tree — filter disabled entries, then delegate to runner
    active_config = [e for e in host_config if not e.get("disabled", False)]
    host_loader = Loader(host_ctx)
    host_loader.start(active_config)

    # 4. Cleanup after the runner (REPL or one-shot) finishes
    host_loader.stop()


if __name__ == "__main__":
    main()