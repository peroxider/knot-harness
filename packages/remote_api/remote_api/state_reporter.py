"""Proactive automation state reporter — stub for knot-harness.

The original clawcodex version imports from ``clawcodex_ext.services.proactive``.
In knot-harness, the proactive service is available via ``ctx.proactive`` when
the proactive plugin is loaded. This stub returns a default inactive state;
the cordis component wires the real service at runtime if available.
"""

from __future__ import annotations

from typing import Any

# Module-level reference set by the cordis component at apply() time.
_controller: Any = None


def _get_state() -> dict[str, Any]:
    if _controller is not None:
        try:
            state = _controller.get_state()
            return state.to_dict()
        except Exception:
            pass
    return {
        "phase": "inactive",
        "focus": "medium",
        "tick_count": 0,
        "activation_source": "",
        "blocked_reason": "",
        "is_active": False,
        "is_blocked": False,
    }


class ProactiveAutomationStateReporter:
    def automation_state(self) -> dict[str, Any]:
        return _get_state()


def current_automation_state() -> dict[str, Any]:
    return ProactiveAutomationStateReporter().automation_state()


def set_proactive_focus(level: str) -> dict[str, Any]:
    if _controller is not None:
        try:
            _controller.set_focus(level)
        except Exception:
            pass
    return _get_state()


__all__ = [
    "ProactiveAutomationStateReporter",
    "current_automation_state",
    "set_proactive_focus",
]