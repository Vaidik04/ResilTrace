"""Logcat capture and crash/ANR scanning."""

from __future__ import annotations

import re

from resiltrace.devices.adb import AdbClient

_FATAL_RE = re.compile(r"FATAL EXCEPTION:.*|Process:\s+([^\s,]+),\s+PID:\s+\d+")


def scan_logcat_crashes(log_text: str, package: str) -> list[str]:
    """Return fatal crash or ANR excerpts belonging to `package`."""
    findings: list[str] = []
    lines = log_text.splitlines()
    for idx, line in enumerate(lines):
        if "FATAL EXCEPTION" in line:
            window = "\n".join(lines[idx : idx + 6])
            if package in window:
                findings.append(window)
        elif f"ANR in {package}" in line:
            window = "\n".join(lines[idx : idx + 4])
            findings.append(window)
    return findings


class LogcatCapture:
    """Manages ADB logcat buffer clearing and run-window collection."""

    def __init__(self, adb: AdbClient, serial: str) -> None:
        self.adb = adb
        self.serial = serial

    def start(self) -> None:
        """Clear prior device logcat ring buffer before scenario steps start."""
        self.adb.run(["logcat", "-c"], serial=self.serial, timeout=10.0, check=False)

    def collect(self) -> str:
        """Dump accumulated logcat lines with threadtime formatting."""
        proc = self.adb.run(
            ["logcat", "-d", "-v", "threadtime"],
            serial=self.serial,
            timeout=20.0,
            check=False,
        )
        return proc.stdout
