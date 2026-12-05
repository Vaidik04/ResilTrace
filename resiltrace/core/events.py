"""Chronological execution timeline recorder."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any, Literal

from resiltrace.core.models import TimelineEvent

EventCategory = Literal[
    "lifecycle",
    "fault",
    "ui",
    "assertion",
    "evidence",
    "cleanup",
    "system",
]


class TimelineRecorder:
    """Thread-safe-enough ordered event stream anchored to scenario start."""

    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self._events: list[TimelineEvent] = []

    def emit(
        self,
        category: EventCategory,
        message: str,
        *,
        step_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> TimelineEvent:
        """Record an event with monotonic millisecond offset and UTC timestamp."""
        offset_ms = int((time.monotonic() - self._t0) * 1000)
        event = TimelineEvent(
            offset_ms=offset_ms,
            timestamp=datetime.now(tz=UTC),
            category=category,
            step_id=step_id,
            message=message,
            details=details or {},
        )
        self._events.append(event)
        return event

    @property
    def events(self) -> list[TimelineEvent]:
        """Return a shallow copy of recorded events in emission order."""
        return list(self._events)

    @property
    def elapsed_seconds(self) -> float:
        """Elapsed wall-clock seconds since recorder creation."""
        return round(time.monotonic() - self._t0, 3)
