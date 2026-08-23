"""Diagnostics — agent health checking and system information reporting.

Provides health check endpoints and system information collection for
monitoring and debugging. Reports on Python version, platform, installed
packages, and registered services.

Registered as ``ctx.diagnostics`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import os
import platform
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class HealthCheck:
    """A single health check result."""

    name: str
    status: str  # "ok", "warning", "error"
    message: str = ""
    duration_ms: float = 0.0


@dataclass
class HealthReport:
    """Aggregate health check report."""

    status: str  # "healthy", "degraded", "unhealthy"
    checks: list[HealthCheck] = field(default_factory=list)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass
class SystemInfo:
    """System and environment information."""

    python_version: str
    platform: str
    platform_version: str
    architecture: str
    hostname: str
    cwd: str
    pid: int
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


def collect_system_info() -> SystemInfo:
    """Collect system and environment information."""
    return SystemInfo(
        python_version=sys.version.split()[0],
        platform=platform.system(),
        platform_version=platform.version(),
        architecture=platform.machine(),
        hostname=platform.node(),
        cwd=os.getcwd(),
        pid=os.getpid(),
    )


def check_python() -> HealthCheck:
    """Check Python interpreter health."""
    t0 = time.perf_counter()
    version = sys.version_info
    if version < (3, 10):
        return HealthCheck(
            name="python",
            status="error",
            message=f"Python {version.major}.{version.minor} is below minimum 3.10",
            duration_ms=(time.perf_counter() - t0) * 1000,
        )
    return HealthCheck(
        name="python",
        status="ok",
        message=f"Python {version.major}.{version.minor}.{version.micro}",
        duration_ms=(time.perf_counter() - t0) * 1000,
    )


def check_disk(path: str | None = None) -> HealthCheck:
    """Check available disk space."""
    t0 = time.perf_counter()
    try:
        import shutil
        p = path or os.getcwd()
        usage = shutil.disk_usage(p)
        free_gb = usage.free / (1024 ** 3)
        if free_gb < 1.0:
            return HealthCheck(
                name="disk",
                status="warning",
                message=f"Low disk space: {free_gb:.1f} GB free",
                duration_ms=(time.perf_counter() - t0) * 1000,
            )
        return HealthCheck(
            name="disk",
            status="ok",
            message=f"{free_gb:.1f} GB free",
            duration_ms=(time.perf_counter() - t0) * 1000,
        )
    except Exception:
        return HealthCheck(
            name="disk",
            status="ok",
            message="unable to check",
            duration_ms=(time.perf_counter() - t0) * 1000,
        )


def check_environment() -> HealthCheck:
    """Check environment variables for common configuration issues."""
    t0 = time.perf_counter()
    warnings = []

    api_keys = ["ANTHROPIC_API_KEY", "OPENAI_API_KEY", "DEEPSEEK_API_KEY"]
    found = [k for k in api_keys if os.environ.get(k)]
    if not found:
        warnings.append("no API key environment variables set")

    if warnings:
        return HealthCheck(
            name="environment",
            status="warning",
            message="; ".join(warnings),
            duration_ms=(time.perf_counter() - t0) * 1000,
        )
    return HealthCheck(
        name="environment",
        status="ok",
        message=f"API keys found: {', '.join(found)}",
        duration_ms=(time.perf_counter() - t0) * 1000,
    )


def run_health_check() -> HealthReport:
    """Run all health checks and return a report."""
    checks = [
        check_python(),
        check_disk(),
        check_environment(),
    ]

    statuses = {c.status for c in checks}
    if "error" in statuses:
        overall = "unhealthy"
    elif "warning" in statuses:
        overall = "degraded"
    else:
        overall = "healthy"

    return HealthReport(status=overall, checks=checks)


def list_services(ctx: Any) -> list[str]:
    """List registered services on the context (best-effort)."""
    services = []
    for attr in dir(ctx):
        if not attr.startswith("_"):
            try:
                val = getattr(ctx, attr)
                if val is not None and not callable(val):
                    services.append(attr)
            except Exception:
                pass
    return sorted(services)


class DiagnosticsComponent:
    """Agent-plane diagnostics service.

    Provides health check endpoints and system information collection
    for monitoring, debugging, and status reporting.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "health_check": run_health_check,
            "system_info": collect_system_info,
            "check_python": check_python,
            "check_disk": check_disk,
            "check_environment": check_environment,
            "list_services": lambda: list_services(ctx),
        }
        dispose = ctx.parent.register("diagnostics", service)
        return dispose


component = DiagnosticsComponent()