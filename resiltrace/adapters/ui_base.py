"""Shared interface for UI automation drivers."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


@dataclass
class UIRunResult:
    """Outcome of executing a single UI flow file."""

    success: bool
    driver: str
    flow_path: str
    duration_seconds: float
    stdout: str = ""
    stderr: str = ""
    observed_texts: list[str] = field(default_factory=list)
    error: str | None = None


class UIAutomationAdapter(Protocol):
    """Protocol implemented by Maestro and built-in ADB UI automation adapters."""

    name: str

    def check_available(self) -> tuple[bool, str]:
        """Return (is_available, diagnostic_message)."""
        ...

    def run_flow(
        self,
        serial: str,
        flow_path: Path,
        params: dict[str, str],
        artifacts_dir: Path,
        timeout_seconds: float,
    ) -> UIRunResult:
        """Execute a flow against the specified device serial."""
        ...
