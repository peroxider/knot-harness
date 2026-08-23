"""Settings store — persistent user preferences management.

Provides a simple key-value settings store with JSON file persistence.
Settings are loaded from disk on startup, held in memory, and flushed
to disk on save. Supports nested keys via dot notation.

Registered as ``ctx.settings`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_FILENAME = "settings.json"


def _get_nested(data: dict[str, Any], key: str) -> Any:
    """Get a value by dot-notation key (e.g. 'editor.fontSize')."""
    parts = key.split(".")
    current: Any = data
    for part in parts:
        if isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def _set_nested(data: dict[str, Any], key: str, value: Any) -> None:
    """Set a value by dot-notation key, creating intermediate dicts as needed."""
    parts = key.split(".")
    current = data
    for part in parts[:-1]:
        if part not in current or not isinstance(current[part], dict):
            current[part] = {}
        current = current[part]
    current[parts[-1]] = value


def _delete_nested(data: dict[str, Any], key: str) -> bool:
    """Delete a value by dot-notation key. Returns True if key existed."""
    parts = key.split(".")
    current = data
    for part in parts[:-1]:
        if not isinstance(current, dict) or part not in current:
            return False
        current = current[part]
    if isinstance(current, dict) and parts[-1] in current:
        del current[parts[-1]]
        return True
    return False


class SettingsStore:
    """In-memory settings store backed by a JSON file.

    Thread-safe for concurrent reads and writes. Settings are persisted
    to disk on ``save()`` and loaded from disk on ``load()``.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = Path(path) if path else self._default_path()
        self._data: dict[str, Any] = {}
        self._lock = threading.RLock()
        self._dirty = False

    @staticmethod
    def _default_path() -> Path:
        """Default settings path: ~/.knot/settings.json"""
        override = os.environ.get("KNOT_SETTINGS_PATH")
        if override:
            return Path(override).expanduser()
        return Path.home() / ".knot" / DEFAULT_FILENAME

    # ── Public API ──

    def get(self, key: str, default: Any = None) -> Any:
        """Get a setting value by key. Supports dot notation."""
        with self._lock:
            value = _get_nested(self._data, key)
            return value if value is not None else default

    def set(self, key: str, value: Any) -> None:
        """Set a setting value. Supports dot notation."""
        with self._lock:
            _set_nested(self._data, key, value)
            self._dirty = True

    def delete(self, key: str) -> bool:
        """Delete a setting. Returns True if the key existed."""
        with self._lock:
            existed = _delete_nested(self._data, key)
            if existed:
                self._dirty = True
            return existed

    def all(self) -> dict[str, Any]:
        """Return a shallow copy of all settings."""
        with self._lock:
            return dict(self._data)

    def load(self) -> None:
        """Load settings from the JSON file on disk."""
        with self._lock:
            if not self._path.exists():
                self._data = {}
                self._dirty = False
                return

            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    self._data = loaded
                    self._dirty = False
                    logger.debug("Loaded settings from %s", self._path)
                else:
                    logger.warning("Settings file is not a JSON object: %s", self._path)
                    self._data = {}
            except (json.JSONDecodeError, OSError) as exc:
                logger.warning("Failed to load settings: %s", exc)
                self._data = {}

    def save(self) -> None:
        """Persist current settings to disk."""
        with self._lock:
            if not self._dirty:
                return

            self._path.parent.mkdir(parents=True, exist_ok=True)

            try:
                with open(self._path, "w", encoding="utf-8") as f:
                    json.dump(self._data, f, indent=2, ensure_ascii=False, sort_keys=True)
                self._dirty = False
                logger.debug("Saved settings to %s", self._path)
            except OSError as exc:
                logger.error("Failed to save settings: %s", exc)

    def reload(self) -> None:
        """Reload settings from disk, discarding unsaved changes."""
        self.load()

    @property
    def path(self) -> Path:
        """The path to the settings file."""
        return self._path

    @property
    def is_dirty(self) -> bool:
        """Whether there are unsaved changes."""
        return self._dirty


class SettingsComponent:
    """Agent-plane user settings service.

    Provides persistent key-value settings storage backed by a JSON file
    at ``~/.knot/settings.json``. Supports nested keys via dot notation
    and thread-safe concurrent access.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._store: SettingsStore | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        path = cfg.get("path")
        self._store = SettingsStore(path=path) if path else SettingsStore()
        self._store.load()

        service = {
            "get": self._store.get,
            "set": self._store.set,
            "delete": self._store.delete,
            "all": self._store.all,
            "save": self._store.save,
            "load": self._store.load,
            "reload": self._store.reload,
            "path": self._store.path,
            "is_dirty": self._store.is_dirty,
        }
        dispose = ctx.parent.register("settings", service)
        return dispose


component = SettingsComponent()