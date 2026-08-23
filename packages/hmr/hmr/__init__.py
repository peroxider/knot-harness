"""Host-plane HMR plugin: watches agent config file and hot-reloads
changed plugins via Loader.reconcile().

When the user edits ``agent.cordis.yml``, this plugin detects the change,
re-reads the config, resolves template variables, filters disabled entries,
and calls ``Loader.reconcile()`` to diff the new config against the running
state — only changed/added/removed entries are reloaded.
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from python_cordis.core.config import load_file


class HmrPlugin:
    """Watches agent.cordis.yml and reconciles the agent loader on change.

    inject = ["parent"]
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._ctx = ctx
        agent_config_path = cfg.get("agent_config_path", "")
        self._agent_config_path = agent_config_path
        self._debounce = float(cfg.get("debounce_seconds", 1.0))
        self._lock = threading.Lock()
        self._last_event_time = 0.0
        self._watcher = None

        if not agent_config_path or not os.path.exists(agent_config_path):
            print(f"[HMR] config file not found: {agent_config_path!r}, HMR disabled")
            return lambda: None

        try:
            from python_cordis.core.hmr import FileWatcher

            self._watcher = FileWatcher(
                [agent_config_path], self._on_file_change, recursive=False
            )
            self._watcher.start()
            print(f"[HMR] Watching {agent_config_path} for changes")
        except ImportError:
            print("[HMR] watchdog not available, HMR disabled (pip install watchdog)")
            self._watcher = None

        def _dispose() -> None:
            if self._watcher is not None:
                self._watcher.stop()
                print("[HMR] Stopped")

        return _dispose

    def _on_file_change(self, event: Any) -> None:
        """Called by the watchdog observer thread on any file event."""
        now = time.time()
        if now - self._last_event_time < self._debounce:
            return
        self._last_event_time = now

        if self._lock.acquire(blocking=False):
            try:
                self._do_reload()
            finally:
                self._lock.release()

    def _do_reload(self) -> None:
        """Re-read the agent config and reconcile the agent loader."""
        try:
            agent_loader = self._ctx.parent.agent_loader
        except AttributeError:
            print("[HMR] Agent loader not yet available, skipping reload")
            return

        try:
            new_config = load_file(self._agent_config_path)
        except FileNotFoundError:
            print(f"[HMR] Config file deleted: {self._agent_config_path}")
            return
        except Exception as exc:
            print(f"[HMR] Failed to parse config: {exc}")
            return

        try:
            entries = [dict(entry) for entry in new_config]
        except Exception as exc:
            print(f"[HMR] Failed to convert config entries: {exc}")
            return

        self._resolve_templates(entries)

        active_entries = [e for e in entries if not e.get("disabled", False)]

        print(f"[HMR] Reloading agent config ({len(active_entries)} active entries)")

        try:
            agent_loader.reconcile(active_entries)
            print("[HMR] Agent config reloaded successfully")
        except Exception as exc:
            print(f"[HMR] Reconcile failed: {exc}")

    def _resolve_templates(self, entries: list[dict[str, Any]]) -> None:
        """Replace {{cwd}} in config string values."""
        try:
            cwd = self._ctx.parent.cmdline_args.cwd
        except AttributeError:
            cwd = os.getcwd()

        for entry in entries:
            cfg = entry.get("config")
            if not isinstance(cfg, dict):
                continue
            for key, val in cfg.items():
                if isinstance(val, str) and "{{cwd}}" in val:
                    cfg[key] = val.replace("{{cwd}}", cwd)


component = HmrPlugin()