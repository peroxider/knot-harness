"""Plan templates — reusable plan structures for plan mode.

Provides formatted plan templates (IMPLEMENTATION_PLAN, REFACTORING_PLAN,
BUG_FIX_PLAN, FEATURE_PLAN) and formatting constants used by the plan_mode
plugin to scaffold structured planning output.

Registered as ``ctx.plan_templates`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

from typing import Any

# ── Formatting constants ──

PLAN_MODE_HEADER = "## Plan Mode"
PLAN_MODE_GUIDANCE = (
    "You are in plan mode. Stay in plan mode until exit_plan_mode succeeds.\n"
    "Do not make any file changes or run destructive commands."
)

# ── Plan templates ──

IMPLEMENTATION_PLAN = """\
## Implementation Plan

### 1. Summary
<!-- Brief description of what this plan implements -->

### 2. Files to Create/Modify
<!-- List each file path and the nature of the change -->

| File | Action | Description |
|------|--------|-------------|
| `path/to/file.py` | create/modify/delete | What changes |

### 3. Data Flow
<!-- Describe how data moves through the system -->

### 4. Dependencies
<!-- List internal and external dependencies -->

### 5. Implementation Steps
<!-- Ordered list of steps to implement -->

1.
2.
3.

### 6. Verification
<!-- How to verify the implementation works -->

- [ ] Tests pass
- [ ] Integration test passes
- [ ] Manual verification steps
"""

REFACTORING_PLAN = """\
## Refactoring Plan

### 1. Motivation
<!-- Why this refactoring is needed -->

### 2. Current State
<!-- Describe the current code structure and its problems -->

### 3. Target State
<!-- Describe the desired code structure -->

### 4. Migration Strategy
<!-- How to move from current to target state safely -->

1.
2.
3.

### 5. Risk Assessment
<!-- What could go wrong and how to mitigate -->

| Risk | Impact | Mitigation |
|------|--------|------------|
| | | |

### 6. Verification
<!-- How to verify the refactoring is correct -->

- [ ] All existing tests pass
- [ ] No behavioral changes
- [ ] Code review complete
"""

BUG_FIX_PLAN = """\
## Bug Fix Plan

### 1. Bug Description
<!-- What is the bug? -->

### 2. Reproduction Steps
<!-- How to reproduce the bug -->

1.
2.
3.

### 3. Root Cause
<!-- What is the underlying cause? -->

### 4. Fix Strategy
<!-- How to fix the bug -->

### 5. Affected Files
<!-- List files that need changes -->

| File | Change | Reason |
|------|--------|--------|
| | | |

### 6. Verification
<!-- How to verify the fix works -->

- [ ] Bug no longer reproduces
- [ ] Regression tests pass
- [ ] No new issues introduced
"""

FEATURE_PLAN = """\
## Feature Plan

### 1. Feature Description
<!-- What does this feature do? -->

### 2. User Stories
<!-- How will users interact with this feature? -->

- As a **user**, I want to **action** so that **benefit**.

### 3. Technical Design
<!-- High-level technical approach -->

### 4. API / Interface
<!-- Public API surface -->

```python
# Example usage
```

### 5. Files to Create/Modify

| File | Action | Description |
|------|--------|-------------|
| | | |

### 6. Implementation Steps

1.
2.
3.

### 7. Verification

- [ ] Unit tests for new functionality
- [ ] Integration tests
- [ ] Documentation updated
"""

# ── Template registry ──

_TEMPLATES: dict[str, str] = {
    "implementation": IMPLEMENTATION_PLAN,
    "refactoring": REFACTORING_PLAN,
    "bug_fix": BUG_FIX_PLAN,
    "feature": FEATURE_PLAN,
}


def get_template(name: str) -> str:
    """Return a plan template by name.

    Available names: ``implementation``, ``refactoring``, ``bug_fix``, ``feature``.
    """
    return _TEMPLATES.get(name, IMPLEMENTATION_PLAN)


def list_templates() -> list[str]:
    """Return the list of available template names."""
    return list(_TEMPLATES.keys())


class PlanTemplatesComponent:
    """Agent-plane plan templates service.

    Provides structured plan templates for the plan_mode plugin to
    scaffold agent planning output during plan-mode sessions.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "get_template": get_template,
            "list_templates": list_templates,
            "FORMAT_HEADER": PLAN_MODE_HEADER,
            "FORMAT_GUIDANCE": PLAN_MODE_GUIDANCE,
        }
        dispose = ctx.parent.register("plan_templates", service)
        return dispose


component = PlanTemplatesComponent()