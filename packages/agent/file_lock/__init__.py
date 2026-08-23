"""Cross-platform file-lock utilities.

Provides a safe ``fcntl.flock`` wrapper and a cross-platform context manager.
The context manager uses ``msvcrt.locking`` on Windows; the lower-level flock
helpers remain no-ops when ``fcntl`` is unavailable.

Ported from ``clawcodex_ext/utils/file_lock.py``.

Registered as ``ctx.file_lock`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
from typing import Iterator

try:
    import fcntl as _fcntl  # type: ignore[import-not-found]

    HAS_FLOCK = True
except ImportError:
    _fcntl = None  # type: ignore[assignment]
    HAS_FLOCK = False

try:
    import msvcrt as _msvcrt  # type: ignore[import-not-found]
except ImportError:
    _msvcrt = None  # type: ignore[assignment]


def flock_exclusive(fd: int, non_blocking: bool = False) -> None:
    """Acquire an exclusive ``flock`` on *fd*.

    On Windows this is a no-op. Raises ``BlockingIOError`` (subclass of
    ``OSError``) when *non_blocking* is ``True`` and the lock is held by
    another process.
    """
    if not HAS_FLOCK or _fcntl is None:
        return
    flags = _fcntl.LOCK_EX
    if non_blocking:
        flags |= _fcntl.LOCK_NB
    _fcntl.flock(fd, flags)


def flock_unlock(fd: int) -> None:
    """Release a ``flock`` on *fd* (no-op on Windows)."""
    if not HAS_FLOCK or _fcntl is None:
        return
    try:
        _fcntl.flock(fd, _fcntl.LOCK_UN)
    except OSError:
        pass


@contextlib.contextmanager
def exclusive_file_lock(lock_path: str | Path) -> Iterator[int]:
    """Acquire an exclusive advisory lock on *lock_path*.

    Uses ``fcntl.flock`` on POSIX and locks the first byte with
    ``msvcrt.locking`` on Windows. Yields the open file descriptor.
    """
    lock_path = Path(lock_path)
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path.touch(exist_ok=True)
    fd = os.open(str(lock_path), os.O_RDWR)
    windows_locked = False
    try:
        if _msvcrt is not None:
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"\0")
            os.lseek(fd, 0, os.SEEK_SET)
            _msvcrt.locking(fd, _msvcrt.LK_LOCK, 1)
            windows_locked = True
        else:
            flock_exclusive(fd)
        yield fd
    finally:
        if windows_locked and _msvcrt is not None:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                _msvcrt.locking(fd, _msvcrt.LK_UNLCK, 1)
            except OSError:
                pass
        else:
            flock_unlock(fd)
        os.close(fd)


# ── Cordis Component ──


class FileLockComponent:
    """Agent-plane cross-platform file-lock utilities.

    Provides ``HAS_FLOCK``, ``flock_exclusive``, ``flock_unlock``,
    and ``exclusive_file_lock`` context manager.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "HAS_FLOCK": HAS_FLOCK,
            "flock_exclusive": flock_exclusive,
            "flock_unlock": flock_unlock,
            "exclusive_file_lock": exclusive_file_lock,
        }
        dispose = ctx.parent.register("file_lock", service)
        return dispose


component = FileLockComponent()