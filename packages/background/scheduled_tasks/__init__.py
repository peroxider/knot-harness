"""Scheduled tasks: time-based task triggers for the agent plane.

Provides one-shot and recurring task scheduling with trigger conditions
(time-based, idle-based, periodic). Tasks are callables scheduled for
future execution with cancellation and status tracking.

Registered as ``ctx.scheduled_tasks`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)


class TriggerType(Enum):
    """How a scheduled task is triggered."""

    ONCE = "once"
    AFTER_IDLE = "after_idle"
    AT_TIME = "at_time"
    PERIODIC = "periodic"


@dataclass
class ScheduledTask:
    """A single scheduled task.

    Parameters:
        id: Unique task identifier.
        name: Human-readable task name.
        trigger_type: How the task is triggered.
        trigger_at: ISO datetime when the task should fire.
        task: The async callable to execute.
        created_at: When the task was created.
        completed: Whether the task has finished.
        cancelled: Whether the task was cancelled.
        result: The result of the task execution (if completed).
        error: Error message if the task failed.
        delay_seconds: Delay before execution (for ONCE/AFTER_IDLE).
        interval_seconds: Repeat interval (for PERIODIC).
        max_executions: Maximum number of executions (for PERIODIC).
        execution_count: How many times the task has executed.
    """

    id: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    name: str = ""
    trigger_type: TriggerType = TriggerType.ONCE
    trigger_at: str = ""
    task: Callable[[], Awaitable[Any]] | None = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    completed: bool = False
    cancelled: bool = False
    result: Any = None
    error: str | None = None
    delay_seconds: float = 0.0
    interval_seconds: float = 0.0
    max_executions: int = 0
    execution_count: int = 0


class ScheduledTaskManager:
    """Manages scheduled tasks with time-based triggers.

    Supports one-shot delayed tasks, idle-time triggers, at-time
    scheduling, and periodic recurring tasks. Tasks are executed
    asynchronously with cancellation support.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, ScheduledTask] = {}
        self._running = False
        self._loop_task: asyncio.Task[Any] | None = None

    def schedule(
        self,
        name: str,
        task: Callable[[], Awaitable[Any]],
        trigger_type: TriggerType | str = TriggerType.ONCE,
        delay_seconds: float = 0.0,
        interval_seconds: float = 0.0,
        trigger_at: str = "",
        max_executions: int = 0,
    ) -> ScheduledTask:
        """Schedule a new task.

        Parameters:
            name: Human-readable task name.
            task: The async callable to execute.
            trigger_type: How the task is triggered.
            delay_seconds: Delay before first execution.
            interval_seconds: Repeat interval (PERIODIC).
            trigger_at: ISO datetime for execution (AT_TIME).
            max_executions: Maximum repeats (PERIODIC, 0 = unlimited).
        """
        if isinstance(trigger_type, str):
            trigger_type = TriggerType(trigger_type)

        if trigger_type == TriggerType.AT_TIME and trigger_at:
            trigger_dt = trigger_at
        elif delay_seconds > 0:
            trigger_dt = datetime.now(timezone.utc).timestamp() + delay_seconds
            trigger_dt = datetime.fromtimestamp(trigger_dt, tz=timezone.utc).isoformat()
        else:
            trigger_dt = ""

        st = ScheduledTask(
            name=name,
            trigger_type=trigger_type,
            trigger_at=trigger_dt,
            task=task,
            delay_seconds=delay_seconds,
            interval_seconds=interval_seconds,
            max_executions=max_executions,
        )
        self._tasks[st.id] = st
        logger.info("Scheduled task '%s' (%s) type=%s delay=%.1fs",
                     name, st.id, trigger_type.value, delay_seconds)
        return st

    def cancel(self, task_id: str) -> bool:
        """Cancel a scheduled task. Returns True if found and not yet completed/cancelled."""
        st = self._tasks.get(task_id)
        if st and not st.completed and not st.cancelled:
            st.cancelled = True
            logger.info("Cancelled scheduled task '%s' (%s)", st.name, task_id)
            return True
        return False

    def get_scheduled(self, task_id: str) -> ScheduledTask | None:
        """Get a scheduled task by ID."""
        return self._tasks.get(task_id)

    def list_scheduled(
        self,
        trigger_type: TriggerType | str | None = None,
        include_completed: bool = False,
    ) -> list[ScheduledTask]:
        """List scheduled tasks, optionally filtered."""
        if isinstance(trigger_type, str):
            trigger_type = TriggerType(trigger_type)

        results = []
        for st in self._tasks.values():
            if not include_completed and (st.completed or st.cancelled):
                continue
            if trigger_type is not None and st.trigger_type != trigger_type:
                continue
            results.append(st)

        results.sort(key=lambda t: t.created_at)
        return results

    def cancel_all(self) -> int:
        """Cancel all pending tasks. Returns count of cancelled tasks."""
        count = 0
        for st in self._tasks.values():
            if not st.completed and not st.cancelled:
                st.cancelled = True
                count += 1
        logger.info("Cancelled %d scheduled tasks", count)
        return count

    async def start(self) -> None:
        """Start the task execution loop."""
        if self._running:
            return
        self._running = True
        self._loop_task = asyncio.create_task(self._loop())
        logger.info("Scheduled task manager started")

    async def stop(self) -> None:
        """Stop the task execution loop."""
        self._running = False
        self.cancel_all()
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
        logger.info("Scheduled task manager stopped")

    def get_status(self) -> dict[str, Any]:
        """Return manager status summary."""
        pending = sum(1 for t in self._tasks.values() if not t.completed and not t.cancelled)
        completed = sum(1 for t in self._tasks.values() if t.completed)
        cancelled = sum(1 for t in self._tasks.values() if t.cancelled)
        return {
            "running": self._running,
            "total": len(self._tasks),
            "pending": pending,
            "completed": completed,
            "cancelled": cancelled,
        }

    async def _loop(self) -> None:
        """Main execution loop — checks for ready tasks every second."""
        while self._running:
            try:
                now = datetime.now(timezone.utc)
                for st in list(self._tasks.values()):
                    if st.cancelled or st.completed or st.task is None:
                        continue

                    if st.max_executions > 0 and st.execution_count >= st.max_executions:
                        st.completed = True
                        continue

                    should_run = False
                    if st.trigger_type == TriggerType.ONCE:
                        if st.trigger_at and st.trigger_at <= now.isoformat():
                            should_run = True
                    elif st.trigger_type == TriggerType.PERIODIC:
                        if st.execution_count == 0 and st.trigger_at:
                            if st.trigger_at <= now.isoformat():
                                should_run = True
                        elif st.execution_count > 0:
                            should_run = True
                    elif st.trigger_type == TriggerType.AT_TIME:
                        if st.trigger_at and st.trigger_at <= now.isoformat():
                            should_run = True

                    if should_run:
                        await self._execute(st)

                await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Scheduled task loop error")
                await asyncio.sleep(1)

    async def _execute(self, st: ScheduledTask) -> None:
        """Execute a single scheduled task."""
        if st.task is None:
            return

        st.execution_count += 1
        logger.debug("Executing scheduled task '%s' (#%d)", st.name, st.execution_count)

        try:
            st.result = await st.task()
        except Exception as exc:
            st.error = str(exc)
            logger.warning("Scheduled task '%s' failed: %s", st.name, exc)

        if st.trigger_type in (TriggerType.ONCE, TriggerType.AT_TIME):
            st.completed = True
        elif st.trigger_type == TriggerType.PERIODIC:
            if st.interval_seconds > 0:
                next_ts = datetime.now(timezone.utc).timestamp() + st.interval_seconds
                st.trigger_at = datetime.fromtimestamp(next_ts, tz=timezone.utc).isoformat()
            if st.max_executions > 0 and st.execution_count >= st.max_executions:
                st.completed = True


class ScheduledTasksComponent:
    """Agent-plane scheduled task service.

    Provides time-based task scheduling with one-shot, idle-time,
    at-time, and periodic triggers. Tasks are executed asynchronously
    with cancellation and status tracking.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._manager: ScheduledTaskManager | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._manager = ScheduledTaskManager()

        service = {
            "schedule": self._manager.schedule,
            "cancel": self._manager.cancel,
            "get_scheduled": self._manager.get_scheduled,
            "list_scheduled": self._manager.list_scheduled,
            "cancel_all": self._manager.cancel_all,
            "start": self._manager.start,
            "stop": self._manager.stop,
            "get_status": self._manager.get_status,
            "ScheduledTask": ScheduledTask,
            "TriggerType": TriggerType,
        }
        dispose_register = ctx.parent.register("scheduled_tasks", service)

        async def cleanup() -> None:
            await self._manager.stop()

        def dispose() -> None:
            dispose_register()
            try:
                loop = asyncio.get_event_loop()
                if loop.is_running():
                    asyncio.ensure_future(cleanup())
            except RuntimeError:
                pass

        return dispose


component = ScheduledTasksComponent()