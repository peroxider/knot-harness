"""Debug utilities — exception formatting, stack inspection, and profiling helpers.

Provides debugging and introspection tools for the agent plane: exception
formatting, stack trace capture, object inspection, execution timing, and
memory usage reporting.

Registered as ``ctx.debug`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import gc
import sys
import time
import traceback
from typing import Any


def format_exception(exc: BaseException | None = None, limit: int | None = None) -> str:
    """Format an exception with full traceback.

    If exc is None, uses the current exception from sys.exc_info().
    """
    if exc is None:
        exc_type, exc_value, exc_tb = sys.exc_info()
        if exc_value is None:
            return "No exception"
        return "".join(traceback.format_exception(exc_type, exc_value, exc_tb, limit=limit))
    return "".join(
        traceback.format_exception(type(exc), exc, exc.__traceback__, limit=limit)
    )


def get_stack_trace(limit: int | None = None, skip: int = 0) -> str:
    """Capture the current stack trace as a string.

    skip: number of innermost frames to skip (default 0).
    """
    frames = traceback.extract_stack(limit=limit)
    if skip > 0:
        frames = frames[:-skip] if skip < len(frames) else []
    return "".join(traceback.format_list(frames))


def _describe_value(obj: Any, max_depth: int, depth: int) -> str:
    """Recursively describe a Python value."""
    if depth > max_depth:
        return "<max depth>"

    if obj is None:
        return "None"
    if isinstance(obj, bool):
        return str(obj)
    if isinstance(obj, (int, float)):
        return str(obj)
    if isinstance(obj, str):
        if len(obj) > 80:
            return repr(obj[:77] + "...")
        return repr(obj)
    if isinstance(obj, (list, tuple)):
        kind = "list" if isinstance(obj, list) else "tuple"
        if len(obj) == 0:
            return f"<empty {kind}>"
        if len(obj) <= 3:
            items = ", ".join(_describe_value(v, max_depth, depth + 1) for v in obj)
            return f"[{items}]"
        items = ", ".join(_describe_value(v, max_depth, depth + 1) for v in obj[:3])
        return f"[{items}, ... (+{len(obj) - 3} more)]"
    if isinstance(obj, dict):
        if len(obj) == 0:
            return "<empty dict>"
        keys = list(obj.keys())[:5]
        parts = []
        for k in keys:
            parts.append(f"{_describe_value(k, max_depth, depth + 1)}: {_describe_value(obj[k], max_depth, depth + 1)}")
        if len(obj) > 5:
            parts.append(f"... (+{len(obj) - 5} more)")
        return "{" + ", ".join(parts) + "}"
    if callable(obj):
        name = getattr(obj, "__name__", str(obj))
        return f"<callable {name}>"
    type_name = type(obj).__name__
    mod = type(obj).__module__
    if mod != "builtins":
        type_name = f"{mod}.{type_name}"
    return f"<{type_name}>"


def _estimate_size(obj: Any) -> str:
    """Estimate the memory size of an object (best-effort)."""
    try:
        size = sys.getsizeof(obj)
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.1f} MB"
    except Exception:
        return "unknown"


def inspect_object(obj: Any, max_depth: int = 3) -> dict[str, Any]:
    """Introspect a Python object and return a summary dict.

    Returns type, module, size estimate, and public attributes.
    """
    result: dict[str, Any] = {
        "type": type(obj).__name__,
        "module": type(obj).__module__,
        "size": _estimate_size(obj),
        "callable": callable(obj),
    }

    if isinstance(obj, (int, float, str, bool, type(None))):
        result["value"] = _describe_value(obj, max_depth, 0)
        return result

    # Collect public attributes
    attrs = {}
    for name in dir(obj):
        if name.startswith("_"):
            continue
        try:
            val = getattr(obj, name)
            attrs[name] = _describe_value(val, max_depth, 1)
        except Exception:
            attrs[name] = "<error>"

    if attrs:
        result["attributes"] = attrs
    return result


def measure_time(fn, *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Measure the execution time of a callable.

    Returns a dict with 'result', 'elapsed_ms', and 'elapsed_s'.
    """
    t0 = time.perf_counter()
    result = fn(*args, **kwargs)
    elapsed = time.perf_counter() - t0
    return {
        "result": result,
        "elapsed_ms": elapsed * 1000,
        "elapsed_s": elapsed,
    }


def get_memory_usage() -> dict[str, Any]:
    """Report process memory usage (best-effort, platform-dependent)."""
    info: dict[str, Any] = {}

    # gc stats
    gc.collect()
    info["gc_count"] = gc.get_count()
    info["gc_enabled"] = gc.isenabled()
    info["object_count"] = len(gc.get_objects())

    # Try resource module (Unix)
    try:
        import resource
        usage = resource.getrusage(resource.RUSAGE_SELF)
        info["max_rss_mb"] = usage.ru_maxrss / 1024
    except ImportError:
        info["max_rss_mb"] = None

    return info


def get_python_info() -> dict[str, Any]:
    """Return detailed Python runtime information."""
    return {
        "version": sys.version,
        "version_info": {
            "major": sys.version_info.major,
            "minor": sys.version_info.minor,
            "micro": sys.version_info.micro,
            "releaselevel": sys.version_info.releaselevel,
        },
        "executable": sys.executable,
        "prefix": sys.prefix,
        "implementation": sys.implementation.name,
        "byteorder": sys.byteorder,
        "maxsize": sys.maxsize,
        "recursionlimit": sys.getrecursionlimit(),
    }


class DebugComponent:
    """Agent-plane debug utilities service.

    Provides exception formatting, stack inspection, object introspection,
    execution timing, memory usage reporting, and Python runtime info.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "format_exception": format_exception,
            "get_stack_trace": get_stack_trace,
            "inspect_object": inspect_object,
            "measure_time": measure_time,
            "get_memory_usage": get_memory_usage,
            "get_python_info": get_python_info,
        }
        dispose = ctx.parent.register("debug", service)
        return dispose


component = DebugComponent()
