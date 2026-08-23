"""Monitor: health check and observability for the agent.

Provides a health check registry and runner for monitoring the status
of agent services, dependencies, and system resources. Supports
scheduled checks, timeout enforcement, and health report generation.

Registered as ``ctx.monitor`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class HealthStatus(Enum):
    """Health status of a check or the overall system."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


@dataclass
class CheckResult:
    """Result of a single health check execution.

    Parameters:
        id: Unique result identifier.
        check_name: The name of the check that produced this result.
        status: Health status result.
        message: Human-readable result message.
        duration_ms: Execution time in milliseconds.
        timestamp: ISO UTC when the check ran.
        error: Error message if the check raised an exception.
        metadata: Arbitrary extra data from the check.
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    check_name: str = ""
    status: HealthStatus = HealthStatus.UNKNOWN
    message: str = ""
    duration_ms: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    error: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class HealthCheck:
    """Definition of a health check.

    Parameters:
        name: Unique check name.
        description: What this check validates.
        check_fn: Callable that returns (status, message, metadata) or
            raises an exception on failure.
        interval_seconds: Minimum interval between automatic runs (0 = every poll).
        timeout_seconds: Maximum execution time before marking as unhealthy.
        tags: Categorization tags.
        enabled: Whether this check is active.
    """

    name: str
    description: str = ""
    check_fn: Callable[[], tuple[HealthStatus, str, dict[str, Any]]] | None = None
    interval_seconds: float = 0.0
    timeout_seconds: float = 5.0
    tags: list[str] = field(default_factory=list)
    enabled: bool = True


class Monitor:
    """Health check registry and runner.

    Manages a set of named health checks, runs them on demand, enforces
    timeouts, tracks execution history, and generates aggregate health
    reports.
    """

    def __init__(self) -> None:
        self._checks: dict[str, HealthCheck] = {}
        self._history: dict[str, list[CheckResult]] = {}
        self._last_run: dict[str, str] = {}
        self._max_history_per_check = 100

    def register_check(
        self,
        name: str,
        check_fn: Callable[[], tuple[HealthStatus, str, dict[str, Any]]],
        description: str = "",
        interval_seconds: float = 0.0,
        timeout_seconds: float = 5.0,
        tags: list[str] | None = None,
    ) -> HealthCheck:
        """Register a new health check. Overwrites if name already exists.

        The check_fn should return a tuple of (status, message, metadata).
        If it raises an exception, the check is marked as UNHEALTHY with
        the exception message as the error.
        """
        check = HealthCheck(
            name=name,
            description=description,
            check_fn=check_fn,
            interval_seconds=interval_seconds,
            timeout_seconds=timeout_seconds,
            tags=tags or [],
        )
        self._checks[name] = check
        if name not in self._history:
            self._history[name] = []
        logger.debug("Registered health check: %s", name)
        return check

    def unregister_check(self, name: str) -> bool:
        """Remove a health check. Returns True if it existed."""
        if name in self._checks:
            del self._checks[name]
            self._history.pop(name, None)
            self._last_run.pop(name, None)
            return True
        return False

    def get_check(self, name: str) -> HealthCheck | None:
        """Get a check definition by name."""
        return self._checks.get(name)

    def list_checks(self, tag: str = "", enabled_only: bool = False) -> list[HealthCheck]:
        """List registered checks, optionally filtered by tag or enabled status."""
        results = []
        for check in self._checks.values():
            if enabled_only and not check.enabled:
                continue
            if tag and tag not in check.tags:
                continue
            results.append(check)
        results.sort(key=lambda c: c.name)
        return results

    def run_check(self, name: str, force: bool = False) -> CheckResult | None:
        """Run a single health check. Returns the result or None if not found.

        If force is False and the check has an interval, the check is
        skipped if it was run within the interval window.
        """
        check = self._checks.get(name)
        if check is None or not check.enabled:
            return None

        if check.check_fn is None:
            return None

        # Respect interval unless forced
        if not force and check.interval_seconds > 0:
            last = self._last_run.get(name)
            if last:
                try:
                    last_dt = datetime.fromisoformat(last)
                    elapsed = (datetime.now(timezone.utc) - last_dt.replace(tzinfo=timezone.utc)).total_seconds()
                    if elapsed < check.interval_seconds:
                        return None
                except Exception:
                    pass

        start = time.monotonic()
        timestamp = datetime.now(timezone.utc).isoformat()

        try:
            status, message, metadata = check.check_fn()
            error = ""
        except Exception as exc:
            status = HealthStatus.UNHEALTHY
            message = f"Check raised exception: {exc}"
            metadata = {}
            error = str(exc)
            logger.warning("Health check '%s' failed: %s", name, exc)

        duration_ms = (time.monotonic() - start) * 1000

        if duration_ms > check.timeout_seconds * 1000:
            status = HealthStatus.DEGRADED
            message = f"Check timed out ({duration_ms:.0f}ms > {check.timeout_seconds * 1000:.0f}ms). {message}"

        result = CheckResult(
            check_name=name,
            status=status,
            message=message,
            duration_ms=round(duration_ms, 2),
            timestamp=timestamp,
            error=error,
            metadata=metadata,
        )

        self._history.setdefault(name, []).append(result)
        if len(self._history[name]) > self._max_history_per_check:
            self._history[name] = self._history[name][-self._max_history_per_check:]
        self._last_run[name] = timestamp

        logger.debug("Health check '%s': %s (%.2fms)", name, status.value, duration_ms)
        return result

    def run_all_checks(self, force: bool = False, tag: str = "") -> list[CheckResult]:
        """Run all registered checks. Returns results for checks that actually ran."""
        results = []
        for check in self._checks.values():
            if tag and tag not in check.tags:
                continue
            result = self.run_check(check.name, force=force)
            if result is not None:
                results.append(result)
        return results

    def get_health_report(self) -> dict[str, Any]:
        """Generate an aggregate health report.

        The overall status is the worst status across all checks that
        have been run at least once.
        """
        check_statuses: dict[str, str] = {}
        unhealthy: list[str] = []
        degraded: list[str] = []

        for name in self._checks:
            history = self._history.get(name, [])
            if history:
                latest = history[-1]
                check_statuses[name] = latest.status.value
                if latest.status == HealthStatus.UNHEALTHY:
                    unhealthy.append(name)
                elif latest.status == HealthStatus.DEGRADED:
                    degraded.append(name)
            else:
                check_statuses[name] = "unknown"

        if unhealthy:
            overall = HealthStatus.UNHEALTHY.value
        elif degraded:
            overall = HealthStatus.DEGRADED.value
        elif all(v == "healthy" for v in check_statuses.values()):
            overall = HealthStatus.HEALTHY.value
        else:
            overall = HealthStatus.UNKNOWN.value

        return {
            "overall": overall,
            "checks": check_statuses,
            "unhealthy": unhealthy,
            "degraded": degraded,
            "total_checks": len(self._checks),
            "healthy_count": sum(1 for v in check_statuses.values() if v == "healthy"),
            "unhealthy_count": len(unhealthy),
            "degraded_count": len(degraded),
            "unknown_count": sum(1 for v in check_statuses.values() if v == "unknown"),
        }

    def get_check_history(self, name: str, limit: int = 20) -> list[CheckResult]:
        """Get execution history for a specific check."""
        history = self._history.get(name, [])
        return list(reversed(history))[:limit]

    def get_latest_result(self, name: str) -> CheckResult | None:
        """Get the most recent result for a check."""
        history = self._history.get(name, [])
        return history[-1] if history else None

    def clear_history(self, name: str = "") -> None:
        """Clear history for a specific check or all checks if name is empty."""
        if name:
            self._history.pop(name, None)
        else:
            self._history.clear()

    def clear(self) -> None:
        """Clear all checks and history."""
        self._checks.clear()
        self._history.clear()
        self._last_run.clear()


# ── Built-in check factories ──

def make_python_info_check() -> HealthCheck:
    """Factory for a check that reports Python interpreter info."""
    import sys

    def _check() -> tuple[HealthStatus, str, dict[str, Any]]:
        return (
            HealthStatus.HEALTHY,
            f"Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            {
                "version": sys.version,
                "executable": sys.executable,
                "platform": sys.platform,
            },
        )

    return HealthCheck(
        name="python_info",
        description="Python interpreter health",
        check_fn=_check,
        tags=["system"],
    )


def make_memory_check(threshold_mb: float = 100) -> HealthCheck:
    """Factory for a check that monitors available memory."""

    def _check() -> tuple[HealthStatus, str, dict[str, Any]]:
        try:
            import psutil
            mem = psutil.virtual_memory()
            available_mb = mem.available / (1024 * 1024)
            if available_mb < threshold_mb:
                return (
                    HealthStatus.DEGRADED,
                    f"Low memory: {available_mb:.0f}MB available (threshold: {threshold_mb}MB)",
                    {"available_mb": round(available_mb, 1), "total_mb": round(mem.total / (1024 * 1024), 1)},
                )
            return (
                HealthStatus.HEALTHY,
                f"Memory OK: {available_mb:.0f}MB available",
                {"available_mb": round(available_mb, 1), "total_mb": round(mem.total / (1024 * 1024), 1)},
            )
        except ImportError:
            return (HealthStatus.UNKNOWN, "psutil not installed", {})

    return HealthCheck(
        name="memory",
        description=f"Available memory check (threshold: {threshold_mb}MB)",
        check_fn=_check,
        tags=["system", "resources"],
    )


class MonitorComponent:
    """Agent-plane health monitoring service.

    Provides a health check registry and runner for monitoring agent
    services, system resources, and dependencies. Supports scheduled
    checks, timeout enforcement, and aggregate health reporting.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._monitor: Monitor | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._monitor = Monitor()

        # Register built-in checks from config
        cfg = config or {}
        builtins = cfg.get("builtin_checks", ["python_info"])
        if "python_info" in builtins:
            check = make_python_info_check()
            self._monitor.register_check(
                name=check.name,
                check_fn=check.check_fn,
                description=check.description,
                interval_seconds=check.interval_seconds,
                timeout_seconds=check.timeout_seconds,
                tags=check.tags,
            )

        service = {
            "register_check": self._monitor.register_check,
            "unregister_check": self._monitor.unregister_check,
            "get_check": self._monitor.get_check,
            "list_checks": self._monitor.list_checks,
            "run_check": self._monitor.run_check,
            "run_all_checks": self._monitor.run_all_checks,
            "get_health_report": self._monitor.get_health_report,
            "get_check_history": self._monitor.get_check_history,
            "get_latest_result": self._monitor.get_latest_result,
            "clear_history": self._monitor.clear_history,
            "clear": self._monitor.clear,
            "HealthCheck": HealthCheck,
            "HealthStatus": HealthStatus,
            "CheckResult": CheckResult,
            "make_python_info_check": make_python_info_check,
            "make_memory_check": make_memory_check,
        }
        dispose = ctx.parent.register("monitor", service)
        return dispose


component = MonitorComponent()