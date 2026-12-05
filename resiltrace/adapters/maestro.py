"""Maestro CLI adapter for declarative Android UI flows."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from resiltrace.adapters.ui_base import UIRunResult


class MaestroAdapter:
    """Executes Maestro YAML flows against an attached Android serial."""

    name = "maestro"

    def __init__(self, maestro_bin: str | None = None) -> None:
        self.maestro_bin = maestro_bin or shutil.which("maestro") or "maestro"

    def check_available(self) -> tuple[bool, str]:
        resolved = shutil.which(self.maestro_bin)
        if not resolved:
            return (
                False,
                "Maestro CLI not found on PATH. Install Maestro or switch driver.type to 'adb_ui'.",
            )
        return True, f"Maestro available at {resolved}"

    def run_flow(
        self,
        serial: str,
        flow_path: Path,
        params: dict[str, str],
        artifacts_dir: Path,
        timeout_seconds: float,
    ) -> UIRunResult:
        ok, msg = self.check_available()
        if not ok:
            return UIRunResult(
                success=False,
                driver=self.name,
                flow_path=str(flow_path),
                duration_seconds=0.0,
                error=msg,
            )

        debug_dir = artifacts_dir / "maestro-debug"
        debug_dir.mkdir(parents=True, exist_ok=True)
        cmd = [self.maestro_bin, "--device", serial, "test", str(flow_path)]
        for key, value in params.items():
            cmd.extend(["-e", f"{key}={value}"])
        cmd.extend(["--debug-output", str(debug_dir)])

        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return UIRunResult(
                success=False,
                driver=self.name,
                flow_path=str(flow_path),
                duration_seconds=round(time.monotonic() - t0, 3),
                error=f"Maestro timed out after {timeout_seconds}s",
            )

        duration = round(time.monotonic() - t0, 3)
        return UIRunResult(
            success=proc.returncode == 0,
            driver=self.name,
            flow_path=str(flow_path),
            duration_seconds=duration,
            stdout=proc.stdout,
            stderr=proc.stderr,
            error=None if proc.returncode == 0 else f"Maestro exited with code {proc.returncode}",
        )
