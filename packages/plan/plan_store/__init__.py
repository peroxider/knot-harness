"""Plan Store: atomic JSON-on-disk persistence for hierarchical plans.

Provides a thread-safe ``PlanStore`` that persists ``Plan`` instances as
individual JSON files with atomic writes (write-to-temp, then rename).
No caching — every load reads from disk, every save writes through.

Ported from ``clawcodex_ext/services/ultraplan/store.py``.

Registered as ``ctx.plan_store`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


# ── Local Exceptions ──

class PlanStoreError(RuntimeError):
    """Base error for plan store operations."""


class PlanNotFoundError(PlanStoreError):
    """Raised when loading a plan id that does not exist on disk."""


class PlanCorruptError(PlanStoreError):
    """Raised when a plan file cannot be parsed or fails validation."""


# ── PlanStore ──

class PlanStore:
    """Persist and retrieve Plan instances as JSON files.

    The store does not cache plans in memory: every ``load`` reads from
    disk and every ``save`` writes through. This keeps the on-disk state
    authoritative and avoids stale-cache bugs.

    Parameters:
        data_dir: Directory where plan JSON files are stored.
    """

    def __init__(self, data_dir: Path | str) -> None:
        self._data_dir = Path(data_dir)
        self._lock = threading.RLock()
        self._data_dir.mkdir(parents=True, exist_ok=True)

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    def _plan_path(self, plan_id: str) -> Path:
        return self._data_dir / f"{plan_id}.json"

    def save(self, plan: Any) -> Path:
        """Persist a Plan instance to disk with an atomic write.

        Parameters:
            plan: A Plan instance with ``id`` and ``to_dict()``.

        Returns:
            The path to the written file.
        """
        if not hasattr(plan, "to_dict") or not hasattr(plan, "id"):
            raise TypeError("PlanStore.save expects an object with 'id' and 'to_dict()'")
        with self._lock:
            target = self._plan_path(plan.id)
            payload = plan.to_dict()
            self._atomic_write(target, payload)
            return target

    def load(self, plan_id: str, plan_class: type | None = None) -> Any:
        """Load a plan from disk and deserialize it.

        Parameters:
            plan_id: The plan identifier.
            plan_class: Optional class with a ``from_dict(data)`` classmethod.
                If omitted, returns the raw dict.

        Returns:
            A Plan instance (if plan_class is provided) or a dict.
        """
        if not isinstance(plan_id, str) or not plan_id:
            raise ValueError("plan_id must be a non-empty string")
        with self._lock:
            target = self._plan_path(plan_id)
            if not target.exists():
                raise PlanNotFoundError(f"plan {plan_id!r} not found at {target}")
            try:
                raw = target.read_text(encoding="utf-8")
                data: Any = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise PlanCorruptError(f"plan {plan_id!r} contains invalid JSON: {exc}") from exc
            except OSError as exc:
                raise PlanCorruptError(f"plan {plan_id!r} could not be read: {exc}") from exc
        if plan_class is not None:
            try:
                return plan_class.from_dict(data)
            except (ValueError, TypeError) as exc:
                raise PlanCorruptError(f"plan {plan_id!r} failed validation: {exc}") from exc
        return data

    def exists(self, plan_id: str) -> bool:
        """Check whether a plan exists on disk."""
        with self._lock:
            return self._plan_path(plan_id).exists()

    def delete(self, plan_id: str) -> None:
        """Delete a plan file. No-op if the plan does not exist."""
        with self._lock:
            target = self._plan_path(plan_id)
            try:
                target.unlink()
            except FileNotFoundError:
                return

    def list_plans(self) -> list[dict[str, Any]]:
        """List all plans, returning minimal metadata for each.

        Returns:
            A list of dicts with keys: ``id``, ``status``, ``title``.
        """
        with self._lock:
            out: list[dict[str, Any]] = []
            for path in sorted(self._data_dir.glob("*.json")):
                try:
                    raw = path.read_text(encoding="utf-8")
                    data: Any = json.loads(raw)
                except (json.JSONDecodeError, OSError):
                    continue
                out.append({
                    "id": data.get("id", path.stem),
                    "status": data.get("status", "unknown"),
                    "title": data.get("title", ""),
                })
            return out

    def _atomic_write(self, target: Path, payload: dict[str, Any]) -> None:
        fd, tmp_path = tempfile.mkstemp(
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=str(self._data_dir),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp_path, target)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """Acquire the store's lock for a multi-call critical section.

        This is exposed for callers that want to make several load/save
        calls atomically w.r.t. other threads. The store is in-process,
        so this does not protect against cross-process writes.
        """
        with self._lock:
            yield


# ── Cordis Component ──

class PlanStoreComponent:
    """Agent-plane plan persistence service.

    Provides ``PlanStore`` for atomic JSON-on-disk plan persistence with
    thread-safe save/load/delete/list operations. Designed to work with
    ``Plan`` instances from ``ctx.plan_models``.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "PlanStore": PlanStore,
            "PlanStoreError": PlanStoreError,
            "PlanNotFoundError": PlanNotFoundError,
            "PlanCorruptError": PlanCorruptError,
        }
        dispose = ctx.parent.register("plan_store", service)
        return dispose


component = PlanStoreComponent()