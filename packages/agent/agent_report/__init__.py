"""Disk-backed agent report store.

Persists Explore and Plan agent reports to disk in dual format
(``.md`` for humans, ``.json`` for machines). Thread-safe atomic
writes via tempfile + os.replace.

Registered as ``ctx.agent_report`` on the Agent plane.

inject = ["parent"]
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# --- Public dataclasses ---


@dataclass(frozen=True)
class ExploreReport:
    """Structured form of an Explore agent's final report."""

    agent_id: str
    session_id: str
    title: str
    summary: str
    findings: tuple[str, ...] = field(default_factory=tuple)
    critical_files: tuple[str, ...] = field(default_factory=tuple)
    raw_markdown: str = ""
    created_at: str = ""


@dataclass(frozen=True)
class PlanDocument:
    """Structured form of a Plan agent's final report."""

    agent_id: str
    session_id: str
    title: str
    summary: str
    steps: tuple[str, ...] = field(default_factory=tuple)
    critical_files: tuple[str, ...] = field(default_factory=tuple)
    raw_markdown: str = ""
    created_at: str = ""


# --- Path helpers ---


def _safe_segment(value: str) -> str:
    """Make a value filesystem-safe (alnum / ``._-``)."""
    cleaned = "".join(
        ch if ch.isalnum() or ch in "._-" else "-" for ch in value
    ).strip("-._")
    return cleaned or "unknown"


# --- Atomic write primitives ---


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(path.parent), prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


# --- Markdown renderers ---


def _render_explore_markdown(report: ExploreReport) -> str:
    lines: list[str] = [
        f"# {report.title or 'Explore Report'}",
        "",
        f"- Agent: `{report.agent_id}`",
        f"- Session: `{report.session_id}`",
        f"- Created: `{report.created_at or '(unknown)'}`",
        "",
    ]
    if report.summary:
        lines.extend(["## Summary", "", report.summary, ""])
    if report.findings:
        lines.append("## Findings")
        lines.append("")
        for finding in report.findings:
            lines.append(f"- {finding}")
        lines.append("")
    if report.critical_files:
        lines.append("## Critical Files")
        lines.append("")
        for path in report.critical_files:
            lines.append(f"- `{path}`")
        lines.append("")
    if report.raw_markdown:
        lines.extend(["## Full Report", "", report.raw_markdown, ""])
    return "\n".join(lines).rstrip() + "\n"


def _render_plan_markdown(plan: PlanDocument) -> str:
    lines: list[str] = [
        f"# {plan.title or 'Implementation Plan'}",
        "",
        f"- Agent: `{plan.agent_id}`",
        f"- Session: `{plan.session_id}`",
        f"- Created: `{plan.created_at or '(unknown)'}`",
        "",
    ]
    if plan.summary:
        lines.extend(["## Summary", "", plan.summary, ""])
    if plan.steps:
        lines.append("## Steps")
        lines.append("")
        for idx, step in enumerate(plan.steps, start=1):
            lines.append(f"{idx}. {step}")
        lines.append("")
    if plan.critical_files:
        lines.append("## Critical Files for Implementation")
        lines.append("")
        for path in plan.critical_files:
            lines.append(f"- `{path}`")
        lines.append("")
    if plan.raw_markdown:
        lines.extend(["## Full Report", "", plan.raw_markdown, ""])
    return "\n".join(lines).rstrip() + "\n"


# --- Critical-files parser ---

_CRITICAL_HEADING_RE = re.compile(
    r"^#{1,6}\s*Critical Files[^\n]*\n+(?P<body>.*?)(?=\n#{1,6}\s|\Z)",
    re.MULTILINE | re.IGNORECASE | re.DOTALL,
)
_BULLET_RE = re.compile(r"^[ \t]*[-*][ \t]+(?P<text>\S.*)$", re.MULTILINE)


def parse_critical_files(markdown: str) -> tuple[str, ...]:
    """Pull file paths from the ``### Critical Files ...`` section."""
    if not markdown:
        return ()
    match = _CRITICAL_HEADING_RE.search(markdown)
    if not match:
        return ()
    body = match.group("body")
    files: list[str] = []
    for line_match in _BULLET_RE.finditer(body):
        text = line_match.group("text").strip().strip("`")
        if text:
            files.append(text)
    return tuple(files)


# --- Timestamp helper ---


def now_iso_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Report store ---


class ReportStore:
    """Thread-safe writer for Explore and Plan reports."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir
        self._lock = threading.RLock()

    @property
    def base_dir(self) -> Path:
        return self._base_dir

    def _session_dir(self, kind: str, session_id: str) -> Path:
        return self._base_dir / _safe_segment(kind) / _safe_segment(session_id)

    def save_explore(self, report: ExploreReport) -> Path:
        with self._lock:
            session_dir = self._session_dir("explore", report.session_id)
            stem = _safe_segment(report.agent_id) or "agent"
            md_path = session_dir / f"{stem}.md"
            json_path = md_path.with_suffix(".json")
            markdown = _render_explore_markdown(report)
            payload = asdict(report)
            payload["findings"] = list(report.findings)
            payload["critical_files"] = list(report.critical_files)
            payload["kind"] = "explore"
            _atomic_write_text(md_path, markdown)
            _atomic_write_json(json_path, payload)
            return md_path

    def save_plan(self, plan: PlanDocument) -> Path:
        with self._lock:
            session_dir = self._session_dir("plan", plan.session_id)
            stem = _safe_segment(plan.agent_id) or "agent"
            md_path = session_dir / f"{stem}.md"
            json_path = md_path.with_suffix(".json")
            markdown = _render_plan_markdown(plan)
            payload = asdict(plan)
            payload["steps"] = list(plan.steps)
            payload["critical_files"] = list(plan.critical_files)
            payload["kind"] = "plan"
            _atomic_write_text(md_path, markdown)
            _atomic_write_json(json_path, payload)
            return md_path


class AgentReportComponent:
    """Agent-plane report persistence service.

    Provides a ``ReportStore`` instance for persisting agent reports
    to disk. Configure ``directory`` to set the reports root.

    inject = ["parent"]
    """

    inject: list[str] = ["parent"]

    def apply(self, ctx: Any, config: dict[str, Any] | None = None) -> Any:
        cfg = config or {}
        base_dir = Path(
            cfg.get("directory", os.path.join(os.getcwd(), ".knot-reports"))
        ).expanduser().resolve()
        store = ReportStore(base_dir)

        service = {
            "store": store,
            "ExploreReport": ExploreReport,
            "PlanDocument": PlanDocument,
            "parse_critical_files": parse_critical_files,
            "now_iso_utc": now_iso_utc,
        }
        dispose = ctx.parent.register("agent_report", service)
        return dispose


component = AgentReportComponent()