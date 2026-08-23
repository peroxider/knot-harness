"""Goal tracker — cordis-native goal state machine.

Manages the lifecycle of a thread goal: creation, status transitions
(active → paused → blocked → complete), token-budget enforcement,
and usage accounting. Integrates with ``goal_model`` for data types
and ``goal_files`` for large-objective materialization.

Registered as ``ctx.goal_tracker`` on the Agent plane.

inject = ["goal_model", "goal_files", "parent"]
"""

from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)


class GoalTrackerError(RuntimeError):
    """Raised when a goal operation is invalid (e.g. duplicate active goal)."""


class GoalTracker:
    """Per-session goal state machine.

    One active goal per thread. Tracks status, token budget, and usage.
    Uses in-memory storage; persistence can be added via injection later.

    inject = ["goal_model", "goal_files", "parent"]
    """

    inject = ["goal_model", "goal_files", "parent"]

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._goal: Any = None  # ThreadGoal | None
        self._ThreadGoal: type | None = None
        self._ThreadGoalStatus: type | None = None
        self._GoalCompletionMode: type | None = None
        self._materialize: Any = None
        self._thread_id: str = ""

    # -- public API --

    def create_goal(
        self,
        objective: str,
        *,
        token_budget: int | None = None,
        completion_mode: str = "tool",
    ) -> Any:
        """Create a new active goal. Fails if an unfinished goal exists.

        Returns the new ``ThreadGoal``, or raises ``GoalTrackerError``.
        """
        with self._lock:
            if self._goal is not None and not self._goal.status.is_terminal():
                raise GoalTrackerError(
                    "An unfinished goal already exists. Complete or clear it first."
                )
            materialized = self._materialize(objective)
            goal = self._ThreadGoal(
                thread_id=self._thread_id,
                goal_id=str(uuid.uuid4()),
                objective=materialized.objective,
                status=self._ThreadGoalStatus.ACTIVE,
                token_budget=token_budget,
                tokens_used=0,
                time_used_seconds=0,
                created_at=datetime.now(timezone.utc),
                updated_at=datetime.now(timezone.utc),
                completion_mode=self._GoalCompletionMode(completion_mode),
            )
            self._goal = goal
            logger.info("Goal created: %s", goal.goal_id)
            return goal

    def get_goal(self) -> Any | None:
        """Return the current goal, or None."""
        return self._goal

    def set_status(self, status: str, *, expected_goal_id: str | None = None) -> Any:
        """Transition the current goal to a new status.

        Returns the updated ``ThreadGoal``, or raises ``GoalTrackerError``.
        """
        with self._lock:
            if self._goal is None:
                raise GoalTrackerError("No active goal")
            if expected_goal_id is not None and self._goal.goal_id != expected_goal_id:
                raise GoalTrackerError("Goal ID mismatch — goal was replaced")
            new_status = self._ThreadGoalStatus.from_wire(status)
            if self._goal.status == self._ThreadGoalStatus.BUDGET_LIMITED:
                if new_status in (self._ThreadGoalStatus.PAUSED, self._ThreadGoalStatus.BLOCKED):
                    return self._goal
            self._goal = self._goal.__class__(
                thread_id=self._goal.thread_id,
                goal_id=self._goal.goal_id,
                objective=self._goal.objective,
                status=new_status,
                token_budget=self._goal.token_budget,
                tokens_used=self._goal.tokens_used,
                time_used_seconds=self._goal.time_used_seconds,
                created_at=self._goal.created_at,
                updated_at=datetime.now(timezone.utc),
                completion_mode=self._goal.completion_mode,
            )
            return self._goal

    def account_usage(
        self,
        token_delta: int,
        time_delta_seconds: int,
        *,
        expected_goal_id: str | None = None,
    ) -> Any | None:
        """Record token and time usage against the current goal.

        Automatically transitions to BUDGET_LIMITED if the token budget
        is exceeded. Returns the updated ``ThreadGoal``, or None.
        """
        with self._lock:
            if self._goal is None:
                return None
            if expected_goal_id is not None and self._goal.goal_id != expected_goal_id:
                return None
            if self._goal.status not in (
                self._ThreadGoalStatus.ACTIVE,
                self._ThreadGoalStatus.BUDGET_LIMITED,
            ):
                return self._goal

            tokens_used = self._goal.tokens_used + max(int(token_delta), 0)
            time_used = self._goal.time_used_seconds + max(int(time_delta_seconds), 0)
            status = self._goal.status
            if (
                status is self._ThreadGoalStatus.ACTIVE
                and self._goal.token_budget is not None
                and tokens_used >= self._goal.token_budget
            ):
                status = self._ThreadGoalStatus.BUDGET_LIMITED

            self._goal = self._goal.__class__(
                thread_id=self._goal.thread_id,
                goal_id=self._goal.goal_id,
                objective=self._goal.objective,
                status=status,
                token_budget=self._goal.token_budget,
                tokens_used=tokens_used,
                time_used_seconds=time_used,
                created_at=self._goal.created_at,
                updated_at=datetime.now(timezone.utc),
                completion_mode=self._goal.completion_mode,
            )
            return self._goal

    def clear_goal(self) -> bool:
        """Remove the current goal. Returns True if a goal was cleared."""
        with self._lock:
            existed = self._goal is not None
            self._goal = None
            return existed

    def is_active(self) -> bool:
        """True if the current goal is in the ACTIVE status."""
        goal = self._goal
        return goal is not None and goal.status.is_active()

    def is_budget_limited(self) -> bool:
        """True if the current goal has exceeded its token budget."""
        goal = self._goal
        return (
            goal is not None
            and goal.status == self._ThreadGoalStatus.BUDGET_LIMITED
        )

    # -- cordis lifecycle --

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}

        gm = ctx.goal_model
        self._ThreadGoal = gm["ThreadGoal"]
        self._ThreadGoalStatus = gm["ThreadGoalStatus"]
        self._GoalCompletionMode = gm["GoalCompletionMode"]

        gf = ctx.goal_files
        self._materialize = gf["materialize_goal_objective"]

        self._thread_id = cfg.get("thread_id", "default")

        service = {
            "create_goal": self.create_goal,
            "get_goal": self.get_goal,
            "set_status": self.set_status,
            "account_usage": self.account_usage,
            "clear_goal": self.clear_goal,
            "is_active": self.is_active,
            "is_budget_limited": self.is_budget_limited,
        }
        dispose = ctx.parent.register("goal_tracker", service)
        return dispose


component = GoalTracker()