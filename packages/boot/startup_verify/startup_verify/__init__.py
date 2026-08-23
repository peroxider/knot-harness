"""Startup verification for cordis agent loader health.

Verifies that all enabled entries have been loaded and activated,
detects leaked services between host and agent planes, and provides
fail-loud unhandled exception handling.

The verifier runs after ``agent_loader.start()`` and before the
agent loop begins, ensuring the agent is in a known-good state.
"""

from __future__ import annotations

import sys
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from python_cordis import Context, Loader


@dataclass
class EntryHealth:
    """Health status of a single cordis entry after startup."""

    id: str
    name: str = ""
    state: Literal["active", "pending", "failed", "disabled"] = "pending"
    missing_services: list[str] = field(default_factory=list)
    error: str | None = None


class StartupVerifier:
    """Verifies agent loader health after startup.

    Usage::

        verifier = StartupVerifier()
        health = verifier.verify_entries_loaded(agent_loader)
        if failed := [h for h in health if h.state == "failed"]:
            print(verifier.health_report(failed), file=sys.stderr)
            sys.exit(1)
    """

    def verify_entries_loaded(self, loader: Loader) -> list[EntryHealth]:
        """Check that every enabled entry has a fiber in the loader.

        Entries with ``disabled: true`` in their config are skipped.
        Entries without a corresponding fiber are marked as ``failed``.
        """
        fibers = loader.fibers()
        health: list[EntryHealth] = []

        for eid, entry in loader._entries.items():
            if entry.get("disabled", False):
                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", entry.get("name", "")),
                        state="disabled",
                    )
                )
                continue

            if eid in fibers:
                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", entry.get("name", "")),
                        state="active",
                    )
                )
            else:
                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", entry.get("name", "")),
                        state="failed",
                        error="Entry has no fiber — loader._instantiate may have failed",
                    )
                )

        return health

    def verify_entries_active(self, loader: Loader) -> list[EntryHealth]:
        """Check that every enabled entry's fiber is active.

        For inactive fibers, identifies missing dependency services
        by checking which declared inject names are not satisfied.
        """
        fibers = loader.fibers()
        health: list[EntryHealth] = []

        for eid, fiber in fibers.items():
            entry = loader._entries.get(eid, {})
            if entry.get("disabled", False):
                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", ""),
                        state="disabled",
                    )
                )
                continue

            if fiber.active:
                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", ""),
                        state="active",
                    )
                )
            else:
                missing = []
                for dep in fiber.inject:
                    if not fiber.ctx._has_service(dep):
                        missing.append(dep)

                health.append(
                    EntryHealth(
                        id=eid,
                        name=entry.get("module", ""),
                        state="pending",
                        missing_services=missing,
                    )
                )

        return health

    def verify_no_leaked_services(
        self, host_ctx: Context, agent_ctx: Context
    ) -> list[str]:
        """Detect services that leaked from agent plane to host plane.

        Compares the service registries of the two contexts and reports
        any agent-plane services that appear in the host plane.
        """
        leaked: list[str] = []
        agent_services = set(agent_ctx._services.keys())
        host_services = set(host_ctx._services.keys())

        for name in agent_services & host_services:
            if agent_ctx._services[name] is host_ctx._services[name]:
                leaked.append(name)

        return leaked

    def health_report(self, entries: list[EntryHealth]) -> str:
        """Generate a human-readable health report for a list of entries."""
        lines = ["Startup Health Report", "=" * 40]

        active = [e for e in entries if e.state == "active"]
        pending = [e for e in entries if e.state == "pending"]
        failed = [e for e in entries if e.state == "failed"]
        disabled = [e for e in entries if e.state == "disabled"]

        lines.append(f"  ACTIVE:   {len(active)}")
        lines.append(f"  PENDING:  {len(pending)}")
        lines.append(f"  FAILED:   {len(failed)}")
        lines.append(f"  DISABLED: {len(disabled)}")
        lines.append("")

        if pending:
            lines.append("Pending Entries (missing dependencies):")
            for e in pending:
                svc_list = ", ".join(e.missing_services)
                lines.append(f"  - {e.id} ({e.name}): missing [{svc_list}]")
            lines.append("")

        if failed:
            lines.append("Failed Entries:")
            for e in failed:
                lines.append(f"  - {e.id} ({e.name}): {e.error}")
            lines.append("")

        return "\n".join(lines)


def install_fail_loud(
    bin_name: str = "knot-harness",
    release: Callable[[], None] | None = None,
) -> None:
    """Install an unhandled exception handler that prints diagnostics and exits.

    Ensures the terminal is restored (via ``release()``) before exiting,
    matching dsh's ``installFailLoud()`` pattern.
    """
    original_excepthook = sys.excepthook

    def _fail_loud(exc_type: type[BaseException], exc_value: BaseException, tb: Any) -> None:
        header = f"{bin_name} failed with an unhandled exception"
        print(f"\n{'=' * len(header)}", file=sys.stderr)
        print(header, file=sys.stderr)
        print(f"{'=' * len(header)}", file=sys.stderr)
        print(f"  Type: {exc_type.__name__}", file=sys.stderr)
        print(f"  Message: {exc_value}", file=sys.stderr)
        print(file=sys.stderr)
        traceback.print_exception(exc_type, exc_value, tb, file=sys.stderr)

        if release is not None:
            try:
                release()
            except Exception:
                pass

        sys.exit(1)

    sys.excepthook = _fail_loud

    def _restore() -> None:
        sys.excepthook = original_excepthook

    return _restore