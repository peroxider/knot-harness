"""Host-plane HMR plugin: watches config files and hot-reloads changed plugins.

Supports multi-file watching for the profile/bundle composition system.
When any watched file changes, the plugin re-composes the full agent config
(patch layers, profile bundles, CLI overlays) and reconciles the running
agent loader via ``Loader.reconcile()``.

Changes since single-file HMR:
- Multi-file watching (base config + bundle dirs + profile dirs)
- Patch re-composition on any file change
- Transactional reload with dry-run validation
- Improved diagnostics (which file changed, entry diff counts)
"""

from __future__ import annotations

import os
import threading
import time
from typing import Any

from python_cordis.core.config import load_file

from knot_harness.packages.config_expressions.config_expressions import (
    ExpressionResolver,
)
from knot_harness.packages.patch.patch import PatchEngine, PatchOptions


class HmrPlugin:
    """Watches config files and reconciles the agent loader on change.

    inject = ["parent"]
    """

    inject = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        self._ctx = ctx
        self._debounce = float(cfg.get("debounce_seconds", 1.0))
        self._lock = threading.Lock()
        self._last_event_time = 0.0
        self._watcher = None

        # Resolve watch paths — supports single agent_config_path (legacy)
        # and multi-path watch_paths (new)
        watch_paths: list[str] = []
        legacy_path = cfg.get("agent_config_path", "")
        if legacy_path and os.path.exists(legacy_path):
            watch_paths.append(legacy_path)

        extra_paths = cfg.get("watch_paths", [])
        if isinstance(extra_paths, list):
            for p in extra_paths:
                if os.path.exists(p) and p not in watch_paths:
                    watch_paths.append(p)

        if not watch_paths:
            print("[HMR] No watch paths configured, HMR disabled")
            return lambda: None

        try:
            from python_cordis.core.hmr import FileWatcher

            self._watcher = FileWatcher(
                watch_paths, self._on_file_change, recursive=True
            )
            self._watcher.start()
            for p in watch_paths:
                print(f"[HMR] Watching {p}")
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

        changed_path = getattr(event, "src_path", "unknown")

        if self._lock.acquire(blocking=False):
            try:
                self._do_reload(changed_path)
            finally:
                self._lock.release()

    def _do_reload(self, changed_path: str) -> None:
        """Re-compose the agent config and reconcile the agent loader."""
        try:
            agent_loader = self._ctx.parent.agent_loader
        except AttributeError:
            print("[HMR] Agent loader not yet available, skipping reload")
            return

        try:
            args = self._ctx.parent.cmdline_args
        except AttributeError:
            args = None

        try:
            new_config = self._build_config(args)
        except Exception as exc:
            print(f"[HMR] Failed to build config: {exc}")
            return

        # Dry-run validation: verify all entries have required fields
        try:
            self._validate_config(new_config)
        except ValueError as exc:
            print(f"[HMR] Config validation failed, keeping current state: {exc}")
            return

        # Compute diff for diagnostics
        try:
            current_entries = list(agent_loader._entries.values())
            engine = PatchEngine()
            diff = engine.diff(current_entries, new_config)
            added = sum(1 for p in diff if p.insert is not None)
            modified = sum(
                1 for p in diff
                if p.insert is None and p.id is not None and (p.config is not None or p.disabled is not None)
            )
            print(
                f"[HMR] {changed_path} changed → "
                f"{len(new_config)} entries ({added} added, {modified} modified)"
            )
        except Exception:
            print(f"[HMR] {changed_path} changed → {len(new_config)} entries")

        active_entries = [e for e in new_config if not e.get("disabled", False)]

        try:
            agent_loader.reconcile(active_entries)
            print("[HMR] Agent config reloaded successfully")
        except Exception as exc:
            print(f"[HMR] Reconcile failed, keeping current state: {exc}")

    def _build_config(self, args: Any) -> list[dict[str, Any]]:
        """Build the full agent config using profile composition or direct load."""
        if args is None:
            return self._load_direct()

        profile_name = getattr(args, "profile", None)
        config_dir = getattr(args, "install_dir", None) or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "config"
        )

        if profile_name:
            return self._build_via_profile(config_dir, profile_name, args)
        else:
            return self._build_via_preset(config_dir, args)

    def _build_via_profile(
        self, config_dir: str, profile_name: str, args: Any
    ) -> list[dict[str, Any]]:
        """Re-compose config via ProfileLoader (bundle patches → profile → overlays)."""
        from knot_harness.packages.profile.profile import ProfileLoader

        loader = ProfileLoader(config_dir)
        profile = loader.load_profile(profile_name)

        # Rebuild --patch overlays
        patch_paths = getattr(args, "patch", []) or []
        overlays = None
        if patch_paths:
            overlays = []
            for pp in patch_paths:
                if os.path.exists(pp):
                    patch_data = load_file(pp)
                    for p in patch_data:
                        overlays.append(PatchOptions(
                            id=p.get("id"),
                            config=dict(p.get("config")) if p.get("config") is not None else None,
                            disabled=p.get("disabled"),
                            insert=[dict(e) for e in p.get("insert")]
                            if p.get("insert") is not None
                            else None,
                        ))

        entries = loader.compose_with_base(profile, overlays=overlays)
        return self._resolve_expressions(entries, config_dir, args)

    def _build_via_preset(
        self, config_dir: str, args: Any
    ) -> list[dict[str, Any]]:
        """Re-load config via legacy preset path."""
        if args.preset == "default":
            config_path = os.path.join(config_dir, "agent.cordis.yml")
        else:
            config_path = os.path.join(config_dir, "presets", args.preset, "agent.cordis.yml")

        if not os.path.exists(config_path):
            raise FileNotFoundError(f"Config not found: {config_path}")

        entries = [dict(e) for e in load_file(config_path)]

        # Apply --patch overlays
        patch_paths = getattr(args, "patch", []) or []
        if patch_paths:
            engine = PatchEngine()
            all_patches: list[PatchOptions] = []
            for pp in patch_paths:
                if os.path.exists(pp):
                    patch_data = load_file(pp)
                    for p in patch_data:
                        all_patches.append(PatchOptions(
                            id=p.get("id"),
                            config=dict(p.get("config")) if p.get("config") is not None else None,
                            disabled=p.get("disabled"),
                            insert=[dict(e) for e in p.get("insert")]
                            if p.get("insert") is not None
                            else None,
                        ))
            entries = engine.apply(entries, all_patches)

        return self._resolve_expressions(entries, config_dir, args)

    def _resolve_expressions(
        self, entries: list[dict[str, Any]], config_dir: str, args: Any
    ) -> list[dict[str, Any]]:
        """Resolve template expressions in all entries' config sections."""
        cwd = getattr(args, "cwd", os.getcwd())
        resolver = ExpressionResolver()
        context = {"cwd": cwd, "install_dir": config_dir}
        return [
            {
                **entry,
                "config": resolver.resolve_config(entry.get("config") or {}, context),
            }
            if entry.get("config") is not None
            else entry
            for entry in entries
        ]

    def _load_direct(self) -> list[dict[str, Any]]:
        """Fallback: load agent.cordis.yml directly."""
        config_dir = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "config"
        )
        path = os.path.join(config_dir, "agent.cordis.yml")
        if os.path.exists(path):
            return [dict(e) for e in load_file(path)]
        return []

    @staticmethod
    def _validate_config(entries: list[dict[str, Any]]) -> None:
        """Dry-run validation: check each entry has required fields.

        Raises ValueError if validation fails.
        """
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict):
                raise ValueError(f"Entry {i} is not a dict: {type(entry)}")
            eid = entry.get("id")
            if not eid:
                raise ValueError(f"Entry {i} missing 'id' field")
            module = entry.get("module")
            if not module and not entry.get("disabled"):
                raise ValueError(f"Entry '{eid}' missing 'module' field and not disabled")


component = HmrPlugin()