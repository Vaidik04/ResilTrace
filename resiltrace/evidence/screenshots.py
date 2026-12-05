"""ADB PNG screenshot capture helper."""

from __future__ import annotations

from pathlib import Path

from resiltrace.devices.adb import AdbClient, AdbCommandError

_PNG_HEADER = b"\x89PNG\r\n\x1a\n"


def capture_screenshot(adb: AdbClient, serial: str, output_path: Path) -> bool:
    """Capture device framebuffer via `exec-out screencap -p` and write PNG to disk."""
    try:
        raw = adb.run_bytes(["exec-out", "screencap", "-p"], serial=serial, timeout=15.0)
    except AdbCommandError:
        return False

    if not raw.startswith(_PNG_HEADER):
        return False
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(raw)
    return True
