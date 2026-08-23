"""Template rendering — simple variable substitution and formatting utilities.

Provides lightweight template rendering with ``{{variable}}`` substitution
and built-in formatting filters. No external dependencies.

Registered as ``ctx.templates`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Any


_VAR_PATTERN = re.compile(r"\{\{(\s*[a-zA-Z_][a-zA-Z0-9_.]*(\s*\|\s*[a-zA-Z_]+)?\s*)\}\}")


def _filter_upper(value: Any) -> str:
    return str(value).upper()


def _filter_lower(value: Any) -> str:
    return str(value).lower()


def _filter_title(value: Any) -> str:
    return str(value).title()


def _filter_default(value: Any, fallback: str = "") -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return fallback
    return str(value)


def _filter_truncate(value: Any, length: int = 80) -> str:
    s = str(value)
    if len(s) <= length:
        return s
    return s[:length - 3] + "..."


def _filter_date(value: Any, fmt: str = "%Y-%m-%d") -> str:
    if isinstance(value, (datetime, date)):
        return value.strftime(fmt)
    return str(value)


_FILTERS: dict[str, Any] = {
    "upper": _filter_upper,
    "lower": _filter_lower,
    "title": _filter_title,
    "default": _filter_default,
    "truncate": _filter_truncate,
    "date": _filter_date,
}


def list_filters() -> list[str]:
    """Return the list of available template filter names."""
    return sorted(_FILTERS)


def _apply_filter(value: Any, filter_name: str) -> str:
    fn = _FILTERS.get(filter_name.strip())
    if fn is None:
        return str(value)
    return str(fn(value))


def _resolve_variable(expr: str, context: dict[str, Any]) -> str:
    expr = expr.strip()
    if "|" in expr:
        var_part, filter_part = expr.split("|", 1)
        value = context.get(var_part.strip(), "")
        return _apply_filter(value, filter_part.strip())
    value = context.get(expr, "")
    return str(value) if value is not None else ""


def render(template: str, **variables: Any) -> str:
    """Render a template string with ``{{variable}}`` substitution.

    Supports optional filters: ``{{ name | upper }}``, ``{{ name | default }}``.

    Built-in variables: ``today`` (ISO date), ``now`` (ISO datetime).
    """
    ctx = dict(variables)
    ctx.setdefault("today", date.today().isoformat())
    ctx.setdefault("now", datetime.now().isoformat())

    def _replace(m: re.Match) -> str:
        return _resolve_variable(m.group(1), ctx)

    return _VAR_PATTERN.sub(_replace, template)


def render_file(path: str | Path, **variables: Any) -> str:
    """Render a template file with variable substitution."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Template file not found: {p}")
    return render(p.read_text(encoding="utf-8"), **variables)


class TemplatesComponent:
    """Agent-plane template rendering service.

    Provides lightweight template rendering with variable substitution
    and built-in formatting filters.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        service = {
            "render": render,
            "render_file": render_file,
            "list_filters": list_filters,
        }
        dispose = ctx.parent.register("templates", service)
        return dispose


component = TemplatesComponent()