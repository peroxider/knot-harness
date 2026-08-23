"""Cron system: scheduled task execution with cron-style expressions.

Provides a lightweight in-process cron scheduler for the agent plane.
Supports cron-style scheduling, one-shot and recurring jobs, job status
tracking, and graceful shutdown. Jobs are Python callables executed
asynchronously on schedule.

Registered as ``ctx.cron_system`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


@dataclass
class CronSchedule:
    """Cron-style schedule specification.

    Each field accepts:
    - ``*`` for every unit
    - A single integer value
    - A comma-separated list of integers
    - ``*/N`` for every N units

    Parameters:
        minute: Minute (0-59).
        hour: Hour (0-23).
        day_of_month: Day of month (1-31).
        month: Month (1-12).
        day_of_week: Day of week (0-6, 0=Monday).
    """

    minute: str = "*"
    hour: str = "*"
    day_of_month: str = "*"
    month: str = "*"
    day_of_week: str = "*"

    @classmethod
    def from_string(cls, expr: str) -> CronSchedule:
        """Parse a 5-field cron expression (minute hour dom month dow)."""
        fields = expr.strip().split()
        if len(fields) != 5:
            raise ValueError(
                f"Cron expression must have 5 fields, got {len(fields)}: {expr!r}"
            )
        return cls(
            minute=fields[0],
            hour=fields[1],
            day_of_month=fields[2],
            month=fields[3],
            day_of_week=fields[4],
        )

    def to_string(self) -> str:
        """Return the canonical 5-field cron expression."""
        return " ".join([
            self.minute, self.hour, self.day_of_month,
            self.month, self.day_of_week,
        ])


def _match_field(value: int, pattern: str) -> bool:
    """Check if a time field value matches a cron pattern."""
    if pattern == "*":
        return True

    # Handle */N (every N)
    if pattern.startswith("*/"):
        try:
            step = int(pattern[2:])
            return value % step == 0
        except ValueError:
            return False

    # Handle comma-separated values
    if "," in pattern:
        for part in pattern.split(","):
            if _match_field(value, part.strip()):
                return True
        return False

    # Handle single value
    try:
        return value == int(pattern)
    except ValueError:
        return False


def _next_matches(dt: datetime, schedule: CronSchedule) -> bool:
    """Check if a datetime matches a cron schedule."""
    # ISO weekday: 1=Monday..7=Sunday, cron: 0=Monday..6=Sunday
    cron_dow = dt.weekday()  # 0=Monday..6=Sunday
    return (
        _match_field(dt.minute, schedule.minute)
        and _match_field(dt.hour, schedule.hour)
        and _match_field(dt.day, schedule.day_of_month)
        and _match_field(dt.month, schedule.month)
        and _match_field(cron_dow, schedule.day_of_week)
    )


@dataclass
class CronJob:
    """A single scheduled cron job.

    Parameters:
        id: Unique job identifier.
        name: Human-readable job name.
        schedule: The cron schedule expression.
        task: The async callable to execute.
        enabled: Whether the job is currently active.
        last_run: When the job last ran (UTC ISO string).
        next_run: When the job will next run (UTC ISO string).
        run_count: Total number of times the job has executed.
        max_runs: Maximum number of runs (None = unlimited).
        timeout: Maximum execution time in seconds.
    """

    id: str
    name: str
    schedule: CronSchedule
    task: Callable[[], Awaitable[Any]]
    enabled: bool = True
    last_run: str | None = None
    next_run: str | None = None
    run_count: int = 0
    max_runs: int | None = None
    timeout: float = 300.0


class CronSystem:
    """In-process cron scheduler for the agent plane.

    Manages scheduled jobs with cron-style expressions. Jobs are checked
    every minute and executed asynchronously. Supports enable/disable,
    start/stop, and job lifecycle management.
    """

    def __init__(self) -> None:
        self._jobs: dict[str, CronJob] = {}
        self._running = False
        self._task: asyncio.Task[Any] | None = None
        self._started_at: str | None = None

    # ── Public API ──

    def add_job(
        self,
        name: str,
        schedule: CronSchedule | str,
        task: Callable[[], Awaitable[Any]],
        job_id: str | None = None,
        enabled: bool = True,
        max_runs: int | None = None,
        timeout: float = 300.0,
    ) -> CronJob:
        """Register a new cron job.

        Parameters:
            name: Human-readable job name.
            schedule: Cron schedule expression or CronSchedule object.
            task: Async callable to execute.
            job_id: Unique identifier (auto-generated if not provided).
            enabled: Whether the job starts enabled.
            max_runs: Maximum number of executions (None = unlimited).
            timeout: Maximum execution time in seconds.

        Returns:
            The created CronJob.

        Raises:
            ValueError: If a job with the given ID already exists.
        """
        jid = job_id or name.lower().replace(" ", "_")
        if jid in self._jobs:
            raise ValueError(f"Job with id '{jid}' already exists")

        if isinstance(schedule, str):
            schedule = CronSchedule.from_string(schedule)

        job = CronJob(
            id=jid,
            name=name,
            schedule=schedule,
            task=task,
            enabled=enabled,
            max_runs=max_runs,
            timeout=timeout,
        )
        self._jobs[jid] = job
        logger.info("Cron job '%s' (%s) added: %s", name, jid, schedule.to_string())
        return job

    def remove_job(self, job_id: str) -> bool:
        """Remove a job by ID. Returns True if the job existed."""
        if job_id in self._jobs:
            del self._jobs[job_id]
            logger.info("Cron job '%s' removed", job_id)
            return True
        return False

    def get_job(self, job_id: str) -> CronJob | None:
        """Get a job by ID."""
        return self._jobs.get(job_id)

    def list_jobs(self) -> list[CronJob]:
        """List all registered jobs."""
        return list(self._jobs.values())

    def enable_job(self, job_id: str) -> bool:
        """Enable a job. Returns False if job not found."""
        job = self._jobs.get(job_id)
        if job:
            job.enabled = True
            return True
        return False

    def disable_job(self, job_id: str) -> bool:
        """Disable a job. Returns False if job not found."""
        job = self._jobs.get(job_id)
        if job:
            job.enabled = False
            return True
        return False

    async def start(self, check_interval: float = 60.0) -> None:
        """Start the scheduler loop.

        Parameters:
            check_interval: Seconds between schedule checks (default 60).
        """
        if self._running:
            return

        self._running = True
        self._started_at = datetime.now(timezone.utc).isoformat()
        self._task = asyncio.create_task(self._loop(check_interval))
        logger.info("Cron system started (check interval: %.0fs)", check_interval)

    async def stop(self) -> None:
        """Stop the scheduler loop gracefully."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Cron system stopped")

    def get_status(self) -> dict[str, Any]:
        """Return scheduler status."""
        return {
            "running": self._running,
            "started_at": self._started_at,
            "job_count": len(self._jobs),
            "enabled_jobs": sum(1 for j in self._jobs.values() if j.enabled),
            "jobs": {
                jid: {
                    "name": j.name,
                    "schedule": j.schedule.to_string(),
                    "enabled": j.enabled,
                    "last_run": j.last_run,
                    "run_count": j.run_count,
                }
                for jid, j in self._jobs.items()
            },
        }

    # ── Internal ──

    async def _loop(self, interval: float) -> None:
        """Main scheduler loop."""
        while self._running:
            try:
                now = datetime.now(timezone.utc)
                for job in list(self._jobs.values()):
                    if not job.enabled:
                        continue
                    if job.max_runs is not None and job.run_count >= job.max_runs:
                        job.enabled = False
                        continue
                    if _next_matches(now, job.schedule):
                        await self._execute_job(job)
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Cron loop error")
                await asyncio.sleep(interval)

    async def _execute_job(self, job: CronJob) -> None:
        """Execute a single job with timeout protection."""
        job.run_count += 1
        job.last_run = datetime.now(timezone.utc).isoformat()
        logger.debug("Cron job '%s' starting (run #%d)", job.name, job.run_count)

        try:
            await asyncio.wait_for(job.task(), timeout=job.timeout)
            logger.debug("Cron job '%s' completed", job.name)
        except asyncio.TimeoutError:
            logger.warning("Cron job '%s' timed out after %.0fs", job.name, job.timeout)
        except asyncio.CancelledError:
            logger.debug("Cron job '%s' cancelled", job.name)
            raise
        except Exception:
            logger.exception("Cron job '%s' failed", job.name)


class CronSystemComponent:
    """Agent-plane cron scheduler service.

    Provides a lightweight in-process cron scheduler for executing
    scheduled tasks. Jobs are registered with cron-style expressions
    and executed asynchronously on their schedule.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._system = CronSystem()

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        service = {
            "add_job": self._system.add_job,
            "remove_job": self._system.remove_job,
            "get_job": self._system.get_job,
            "list_jobs": self._system.list_jobs,
            "enable_job": self._system.enable_job,
            "disable_job": self._system.disable_job,
            "start": self._system.start,
            "stop": self._system.stop,
            "get_status": self._system.get_status,
            "CronJob": CronJob,
            "CronSchedule": CronSchedule,
        }
        dispose_register = ctx.parent.register("cron_system", service)

        # Auto-start if configured
        auto_start = cfg.get("auto_start", False)
        if auto_start:
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(self._system.start())
                else:
                    loop.run_until_complete(self._system.start())
            except RuntimeError:
                pass

        async def cleanup() -> None:
            await self._system.stop()

        def dispose() -> None:
            dispose_register()
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(cleanup())
            except RuntimeError:
                pass

        return dispose


component = CronSystemComponent()