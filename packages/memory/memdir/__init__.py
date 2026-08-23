"""Memory directory path resolution — ported from ``clawcodex_ext/memdir/paths.py``.

Resolves the auto-memory directory path for the current project. The memory
system stores typed memory files under ``~/.knot/projects/<sanitized-path>/memory/``.

Provides path resolution, enable/disable gating, and directory creation.
Together with ``memory_types`` and ``memory_prompt``, this completes the
memory subsystem.

Registered as ``ctx.memdir`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import unicodedata
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_AUTO_MEM_DIRNAME = "memory"
_ENTRYPOINT_NAME = "MEMORY.md"

__all__ = [
    "is_auto_memory_enabled",
    "get_auto_mem_path",
    "get_auto_mem_entrypoint",
    "ensure_memory_dir_exists",
    "sanitize_path",
    "find_canonical_git_root",
    "ENTRYPOINT_NAME",
    "DIR_EXISTS_GUIDANCE",
]

DIR_EXISTS_GUIDANCE = (
    "This directory already exists — write to it directly with the "
    "Write tool (do not run mkdir or check for its existence)."
)


def _is_env_truthy(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in ("1", "true", "yes", "on")


def _is_env_defined_falsy(value: str | None) -> bool:
    if value is None:
        return False
    return value.strip().lower() in ("0", "false", "no", "off")


def is_auto_memory_enabled() -> bool:
    """Whether auto-memory is active for this session.

    Resolution order:
    1. ``KNOT_DISABLE_AUTO_MEMORY`` env (1/true → off, 0/false → on)
    2. Default: enabled
    """
    env_val = os.environ.get("KNOT_DISABLE_AUTO_MEMORY")
    if _is_env_truthy(env_val):
        return False
    if _is_env_defined_falsy(env_val):
        return True
    return True


def get_knot_home() -> str:
    """Return ``$KNOT_HOME`` if set, else ``~/.knot``."""
    override = os.environ.get("KNOT_HOME")
    if override:
        return str(Path(override).expanduser())
    return str(Path.home() / ".knot")


def sanitize_path(path: str) -> str:
    """Flatten a filesystem path into a directory-safe key.

    Replaces ``/``, ``\\``, and ``:`` with ``-`` so that an absolute
    path becomes a single folder name.
    """
    return re.sub(r"[\\/:]+", "-", path)


def find_canonical_git_root(start: str | os.PathLike[str] | None = None) -> str | None:
    """Resolve the canonical work tree shared across worktrees.

    Uses ``git rev-parse --git-common-dir`` to find the main checkout,
    so multiple worktrees of the same repo share one memory directory.
    Returns ``None`` if not in a git repo.
    """
    cwd = str(start) if start else None
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd,
            timeout=5,
        )
        if result.returncode != 0:
            return None
        common = result.stdout.strip()
        if not common:
            return None
    except (subprocess.SubprocessError, OSError, FileNotFoundError):
        return None

    common_path = Path(common)
    if not common_path.is_absolute():
        common_path = (Path(cwd) if cwd else Path.cwd()) / common_path
    common_path = common_path.resolve()

    parts = common_path.parts
    if len(parts) >= 3 and parts[-3] == ".git" and parts[-2] == "worktrees":
        return str(common_path.parents[2])
    if common_path.name == ".git":
        return str(common_path.parent)
    return None


def _get_project_root(start: str | os.PathLike[str] | None = None) -> str:
    """Best-effort project root: canonical git root, else *start* or cwd."""
    canonical = find_canonical_git_root(start)
    if canonical:
        return canonical
    return str(Path(start).resolve()) if start is not None else os.getcwd()


def get_auto_mem_path(
    start: str | os.PathLike[str] | None = None,
) -> str:
    """Resolve the auto-memory directory for the current project.

    Returns an NFC-normalized path with trailing separator.
    ``<knot_home>/projects/<sanitized-git-root>/memory/``
    """
    base = get_knot_home()
    project_root = _get_project_root(start)
    sanitized = sanitize_path(project_root)
    path = os.path.join(base, "projects", sanitized, _AUTO_MEM_DIRNAME) + os.sep
    return unicodedata.normalize("NFC", path)


def get_auto_mem_entrypoint(
    start: str | os.PathLike[str] | None = None,
) -> str:
    """Path to ``MEMORY.md`` inside the auto-memory directory."""
    return os.path.join(get_auto_mem_path(start), _ENTRYPOINT_NAME)


def ensure_memory_dir_exists(memory_dir: str) -> None:
    """Idempotent mkdir for the memory directory.

    Errors other than EEXIST are logged at debug — the prompt is still
    returned, and the model's first Write will surface any real permission
    error.
    """
    try:
        Path(memory_dir).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        logger.debug("ensure_memory_dir_exists failed for %s: %s", memory_dir, exc)


class MemdirComponent:
    """Agent-plane memory directory path resolution service.

    Provides path resolution for the auto-memory filesystem so that
    ``memory_prompt`` can reference the correct directories.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "is_auto_memory_enabled": is_auto_memory_enabled,
            "get_auto_mem_path": get_auto_mem_path,
            "get_auto_mem_entrypoint": get_auto_mem_entrypoint,
            "ensure_memory_dir_exists": ensure_memory_dir_exists,
            "sanitize_path": sanitize_path,
            "find_canonical_git_root": find_canonical_git_root,
            "ENTRYPOINT_NAME": _ENTRYPOINT_NAME,
            "DIR_EXISTS_GUIDANCE": DIR_EXISTS_GUIDANCE,
        }
        dispose = ctx.parent.register("memdir", service)
        return dispose


component = MemdirComponent()