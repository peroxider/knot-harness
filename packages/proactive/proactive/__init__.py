"""Proactive: proactive agent triggers and automation state.

Provides an automation state machine and trigger evaluation system for
proactive agent behavior. Manages activation phases (active, paused,
sleeping, blocked), evaluates condition-based triggers, and generates
suggestions for agent-initiated actions.

Registered as ``ctx.proactive`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

logger = logging.getLogger(__name__)


class AutomationPhase(Enum):
    """Current phase of the proactive automation system."""

    INACTIVE = "inactive"
    ACTIVE = "active"
    PAUSED = "paused"
    SLEEPING = "sleeping"
    BLOCKED = "blocked"


class FocusLevel(Enum):
    """How much attention the agent should devote to proactive triggers."""

    FULL = "full"
    MEDIUM = "medium"
    MINIMAL = "minimal"


@dataclass
class AutomationState:
    """Current state of the proactive automation system.

    Parameters:
        phase: Current automation phase.
        focus: Current focus level.
        tick_count: Number of evaluation ticks since activation.
        activation_source: What activated the system.
        blocked_reason: Why the system is blocked (if BLOCKED).
        blocked_until: Unix timestamp when the block expires.
        last_sleep_until: When the current sleep ends (Unix timestamp).
        last_tick_at: Unix timestamp of the last evaluation tick.
        last_suggestion: The last suggestion that was generated.
    """

    phase: AutomationPhase = AutomationPhase.INACTIVE
    focus: FocusLevel = FocusLevel.MEDIUM
    tick_count: int = 0
    activation_source: str = ""
    blocked_reason: str = ""
    blocked_until: float | None = None
    last_sleep_until: float | None = None
    last_tick_at: float | None = None
    last_suggestion: str = ""

    @property
    def is_active(self) -> bool:
        return self.phase in (AutomationPhase.ACTIVE, AutomationPhase.SLEEPING)

    @property
    def is_blocked(self) -> bool:
        return self.phase == AutomationPhase.BLOCKED

    def to_dict(self) -> dict[str, Any]:
        return {
            "phase": self.phase.value,
            "focus": self.focus.value,
            "tick_count": self.tick_count,
            "activation_source": self.activation_source,
            "blocked_reason": self.blocked_reason,
            "is_active": self.is_active,
            "is_blocked": self.is_blocked,
        }


@dataclass
class ProactiveTrigger:
    """A condition-based trigger for proactive agent behavior.

    Parameters:
        name: Unique trigger name.
        description: What this trigger watches for.
        condition_fn: Callable that returns True when the trigger should fire.
        suggestion_fn: Callable that returns a suggested action string.
        priority: Higher priority triggers are evaluated first.
        cooldown_seconds: Minimum time between firings.
        enabled: Whether this trigger is active.
    """

    name: str
    description: str = ""
    condition_fn: Callable[[], bool] | None = None
    suggestion_fn: Callable[[], str] | None = None
    priority: int = 0
    cooldown_seconds: float = 60.0
    enabled: bool = True
    last_fired_at: float = 0.0


class ProactiveController:
    """Manages proactive automation state and trigger evaluation.

    Controls the automation phase lifecycle, evaluates registered
    triggers against current conditions, and generates suggestions
    for agent-initiated actions.
    """

    def __init__(self) -> None:
        self._state = AutomationState()
        self._triggers: dict[str, ProactiveTrigger] = {}
        self._suggestion_history: list[str] = []
        self._max_history = 50

    # ── Phase management ──

    def activate(self, source: str = "") -> AutomationState:
        """Activate the proactive system."""
        self._state.phase = AutomationPhase.ACTIVE
        self._state.activation_source = source
        self._state.tick_count = 0
        logger.info("Proactive system activated (source: %s)", source or "manual")
        return self._state

    def pause(self, reason: str = "") -> AutomationState:
        """Pause proactive evaluation."""
        self._state.phase = AutomationPhase.PAUSED
        logger.info("Proactive system paused: %s", reason or "manual")
        return self._state

    def resume(self) -> AutomationState:
        """Resume from paused state."""
        if self._state.phase == AutomationPhase.PAUSED:
            self._state.phase = AutomationPhase.ACTIVE
            logger.info("Proactive system resumed")
        return self._state

    def sleep(self, duration_seconds: float = 300.0) -> AutomationState:
        """Put the system to sleep for a duration."""
        self._state.phase = AutomationPhase.SLEEPING
        self._state.last_sleep_until = time.time() + duration_seconds
        logger.info("Proactive system sleeping for %.0fs", duration_seconds)
        return self._state

    def block(self, reason: str, duration_seconds: float = 0.0) -> AutomationState:
        """Block proactive evaluation, optionally with a timeout."""
        self._state.phase = AutomationPhase.BLOCKED
        self._state.blocked_reason = reason
        self._state.blocked_until = time.time() + duration_seconds if duration_seconds > 0 else None
        logger.info("Proactive system blocked: %s", reason)
        return self._state

    def unblock(self) -> AutomationState:
        """Remove a block."""
        if self._state.phase == AutomationPhase.BLOCKED:
            self._state.phase = AutomationPhase.ACTIVE
            self._state.blocked_reason = ""
            self._state.blocked_until = None
            logger.info("Proactive system unblocked")
        return self._state

    def deactivate(self) -> AutomationState:
        """Deactivate the proactive system entirely."""
        self._state = AutomationState()
        logger.info("Proactive system deactivated")
        return self._state

    def set_focus(self, level: FocusLevel | str) -> None:
        """Set the focus level, controlling how many triggers are evaluated."""
        if isinstance(level, str):
            level = FocusLevel(level)
        self._state.focus = level

    def get_state(self) -> AutomationState:
        """Get the current automation state."""
        # Auto-resolve sleep and timed blocks
        now = time.time()
        if self._state.phase == AutomationPhase.SLEEPING and self._state.last_sleep_until:
            if now >= self._state.last_sleep_until:
                self._state.phase = AutomationPhase.ACTIVE
                self._state.last_sleep_until = None
        if self._state.phase == AutomationPhase.BLOCKED and self._state.blocked_until:
            if now >= self._state.blocked_until:
                self._state.phase = AutomationPhase.ACTIVE
                self._state.blocked_reason = ""
                self._state.blocked_until = None
        return self._state

    # ── Trigger management ──

    def register_trigger(
        self,
        name: str,
        condition_fn: Callable[[], bool],
        suggestion_fn: Callable[[], str],
        description: str = "",
        priority: int = 0,
        cooldown_seconds: float = 60.0,
    ) -> ProactiveTrigger:
        """Register a new proactive trigger."""
        trigger = ProactiveTrigger(
            name=name,
            description=description,
            condition_fn=condition_fn,
            suggestion_fn=suggestion_fn,
            priority=priority,
            cooldown_seconds=cooldown_seconds,
        )
        self._triggers[name] = trigger
        logger.debug("Registered proactive trigger: %s (priority=%d)", name, priority)
        return trigger

    def unregister_trigger(self, name: str) -> bool:
        """Remove a trigger. Returns True if it existed."""
        if name in self._triggers:
            del self._triggers[name]
            return True
        return False

    def get_trigger(self, name: str) -> ProactiveTrigger | None:
        """Get a trigger by name."""
        return self._triggers.get(name)

    def list_triggers(self, enabled_only: bool = False) -> list[ProactiveTrigger]:
        """List all registered triggers."""
        triggers = list(self._triggers.values())
        if enabled_only:
            triggers = [t for t in triggers if t.enabled]
        triggers.sort(key=lambda t: (-t.priority, t.name))
        return triggers

    # ── Evaluation ──

    def evaluate_triggers(self, max_suggestions: int = 3) -> list[str]:
        """Evaluate all triggers and return suggestions for those that fire.

        Respects cooldown, focus level, and system phase. Only returns
        suggestions when the system is ACTIVE.
        """
        state = self.get_state()
        if not state.is_active:
            return []

        # Focus level determines how many triggers to check
        focus_limits = {FocusLevel.FULL: 0, FocusLevel.MEDIUM: 10, FocusLevel.MINIMAL: 3}
        max_checks = focus_limits.get(state.focus, 10)

        now = time.time()
        suggestions: list[tuple[int, str]] = []
        checked = 0

        for trigger in self.list_triggers(enabled_only=True):
            if max_checks > 0 and checked >= max_checks:
                break

            if trigger.condition_fn is None or trigger.suggestion_fn is None:
                continue

            # Check cooldown
            if now - trigger.last_fired_at < trigger.cooldown_seconds:
                continue

            checked += 1
            try:
                if trigger.condition_fn():
                    suggestion = trigger.suggestion_fn()
                    trigger.last_fired_at = now
                    suggestions.append((trigger.priority, suggestion))
            except Exception as exc:
                logger.warning("Trigger '%s' evaluation failed: %s", trigger.name, exc)

        suggestions.sort(key=lambda x: -x[0])
        result = [s for _, s in suggestions[:max_suggestions]]

        if result:
            self._state.last_suggestion = result[0]
            self._suggestion_history.extend(result)
            if len(self._suggestion_history) > self._max_history:
                self._suggestion_history = self._suggestion_history[-self._max_history:]

        self._state.tick_count += 1
        self._state.last_tick_at = now
        return result

    def get_suggestion_history(self, limit: int = 20) -> list[str]:
        """Get recent suggestions."""
        return list(reversed(self._suggestion_history))[:limit]

    # ── Prompt generation ──

    def get_proactive_prompt(self) -> str:
        """Generate a system prompt section for proactive behavior.

        Returns a string suitable for inclusion in the agent's system
        prompt, describing the current proactive state and any pending
        suggestions.
        """
        state = self.get_state()
        if state.phase == AutomationPhase.INACTIVE:
            return ""

        lines = ["## Proactive Automation", f"Status: {state.phase.value}"]

        if state.phase == AutomationPhase.BLOCKED:
            lines.append(f"Blocked: {state.blocked_reason}")
        elif state.phase == AutomationPhase.SLEEPING:
            lines.append("The agent is currently in a sleep/cooldown period.")
        elif state.phase == AutomationPhase.ACTIVE:
            lines.append("The agent may proactively suggest actions when appropriate.")
            if state.last_suggestion:
                lines.append(f"Last suggestion: {state.last_suggestion}")

        lines.append(f"Focus level: {state.focus.value}")
        return "\n".join(lines)

    def clear(self) -> None:
        """Reset all state and triggers."""
        self._state = AutomationState()
        self._triggers.clear()
        self._suggestion_history.clear()


class ProactiveComponent:
    """Agent-plane proactive automation service.

    Manages an automation state machine and trigger evaluation system
    for proactive agent behavior. Supports activation phases, focus
    levels, condition-based triggers, and suggestion generation.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def __init__(self) -> None:
        self._controller: ProactiveController | None = None

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        self._controller = ProactiveController()

        service = {
            "activate": self._controller.activate,
            "pause": self._controller.pause,
            "resume": self._controller.resume,
            "sleep": self._controller.sleep,
            "block": self._controller.block,
            "unblock": self._controller.unblock,
            "deactivate": self._controller.deactivate,
            "set_focus": self._controller.set_focus,
            "get_state": self._controller.get_state,
            "register_trigger": self._controller.register_trigger,
            "unregister_trigger": self._controller.unregister_trigger,
            "get_trigger": self._controller.get_trigger,
            "list_triggers": self._controller.list_triggers,
            "evaluate_triggers": self._controller.evaluate_triggers,
            "get_suggestion_history": self._controller.get_suggestion_history,
            "get_proactive_prompt": self._controller.get_proactive_prompt,
            "clear": self._controller.clear,
            "AutomationState": AutomationState,
            "AutomationPhase": AutomationPhase,
            "FocusLevel": FocusLevel,
            "ProactiveTrigger": ProactiveTrigger,
        }
        dispose = ctx.parent.register("proactive", service)
        return dispose


component = ProactiveComponent()