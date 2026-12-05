"""Execution context and transactional LIFO cleanup stack."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from resiltrace.core.events import TimelineRecorder
from resiltrace.core.models import DeviceCapabilities, ScenarioSpec
from resiltrace.core.scheduler import SeededScheduler

RestoreFn = Callable[[], None]
VerifyFn = Callable[[], bool]


@dataclass
class CleanupEntry:
    """Registered rollback callback and optional post-restore verification hook."""

    label: str
    restore_fn: RestoreFn
    verify_fn: VerifyFn | None = None


@dataclass
class CleanupSummary:
    """Result of executing the full LIFO cleanup stack."""

    verified: bool
    errors: list[str] = field(default_factory=list)


class CleanupStack:
    """LIFO stack that attempts every restore hook even when an earlier hook raises."""

    def __init__(self, timeline: TimelineRecorder | None = None) -> None:
        self._entries: list[CleanupEntry] = []
        self._timeline = timeline

    def push(
        self,
        label: str,
        restore_fn: RestoreFn,
        verify_fn: VerifyFn | None = None,
    ) -> None:
        """Push a reversible restoration action onto the stack."""
        self._entries.append(CleanupEntry(label=label, restore_fn=restore_fn, verify_fn=verify_fn))

    def pop_and_run_matching(self, prefix: str) -> CleanupSummary:
        """Run and remove entries matching a module/prefix during explicit fault.restore."""
        remaining: list[CleanupEntry] = []
        matching: list[CleanupEntry] = []
        for entry in self._entries:
            if entry.label.startswith(prefix):
                matching.append(entry)
            else:
                remaining.append(entry)
        self._entries = remaining
        return self._run_entries(reversed(matching))

    def run_all(self) -> CleanupSummary:
        """Drain the entire stack in reverse order (LIFO)."""
        entries = list(reversed(self._entries))
        self._entries.clear()
        return self._run_entries(entries)

    def _run_entries(self, entries: Any) -> CleanupSummary:
        errors: list[str] = []
        verified = True

        for entry in entries:
            try:
                entry.restore_fn()
                if self._timeline:
                    self._timeline.emit("cleanup", f"Restored: {entry.label}")
            except Exception as exc:  # noqa: BLE001 — cleanup must continue for remaining entries
                verified = False
                msg = f"Restore failed for '{entry.label}': {exc}"
                errors.append(msg)
                if self._timeline:
                    self._timeline.emit("cleanup", msg)
                continue

            if entry.verify_fn is not None:
                try:
                    ok = entry.verify_fn()
                    if not ok:
                        verified = False
                        msg = f"Cleanup verification returned false for '{entry.label}'"
                        errors.append(msg)
                        if self._timeline:
                            self._timeline.emit("cleanup", msg)
                except Exception as exc:  # noqa: BLE001
                    verified = False
                    msg = f"Cleanup verify failed for '{entry.label}': {exc}"
                    errors.append(msg)
                    if self._timeline:
                        self._timeline.emit("cleanup", msg)

        return CleanupSummary(verified=verified, errors=errors)

    def __len__(self) -> int:
        return len(self._entries)


@dataclass
class ExecutionContext:
    """Shared mutable execution state passed across steps, fault injectors, and probes."""

    run_id: str
    spec: ScenarioSpec
    scenario_dir: Path
    artifacts_dir: Path
    capabilities: DeviceCapabilities
    timeline: TimelineRecorder
    scheduler: SeededScheduler
    cleanup: CleanupStack
    active_faults: dict[str, Any] = field(default_factory=dict)
    initial_pid: int | None = None
    screenshots: list[str] = field(default_factory=list)
    network_events: list[dict[str, Any]] = field(default_factory=list)
    device_events: list[dict[str, Any]] = field(default_factory=list)
