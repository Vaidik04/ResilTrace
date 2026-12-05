"""Seeded deterministic scheduler for intermittent fault timelines."""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class ScheduledTransition:
    """Single deterministic connectivity or fault transition at an offset."""

    offset_ms: int
    target_state: str  # e.g., "offline" | "online"


class SeededScheduler:
    """Produces repeatable fault transition sequences from an integer seed."""

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self._rng = random.Random(seed)

    def build_intermittent_schedule(
        self,
        total_duration_seconds: float,
        *,
        min_phase_ms: int = 800,
        max_phase_ms: int = 2500,
        start_offline: bool = True,
    ) -> list[ScheduledTransition]:
        """Generate alternating offline/online transitions spanning total_duration_seconds."""
        if total_duration_seconds <= 0:
            return []
        if min_phase_ms <= 0 or max_phase_ms < min_phase_ms:
            raise ValueError("min_phase_ms must be > 0 and <= max_phase_ms")

        total_ms = int(total_duration_seconds * 1000)
        cursor_ms = 0
        state = "offline" if start_offline else "online"
        schedule: list[ScheduledTransition] = []

        while cursor_ms < total_ms:
            schedule.append(ScheduledTransition(offset_ms=cursor_ms, target_state=state))
            cursor_ms += self._rng.randint(min_phase_ms, max_phase_ms)
            state = "online" if state == "offline" else "offline"

        return schedule
