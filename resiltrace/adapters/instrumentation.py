"""Adapter for querying the debug-only Kotlin ResilTraceProbe via ADB content call."""

from __future__ import annotations

import json
from typing import Any

from resiltrace.devices.adb import AdbClient


class ProbeError(RuntimeError):
    """Raised when ResilTraceProbe is unreachable, non-debuggable, or returns invalid JSON."""


def parse_content_call_output(stdout: str) -> dict[str, Any]:
    """Extract JSON payload from `adb shell content call` Bundle[{result=...}] output."""
    text = stdout.strip()
    decoder = json.JSONDecoder()
    if text.startswith("{"):
        obj, _ = decoder.raw_decode(text)
        if isinstance(obj, dict):
            return obj
        raise ProbeError(f"Expected JSON object from probe, got {type(obj).__name__}")

    marker = "result={"
    idx = text.find(marker)
    if idx == -1:
        raise ProbeError(f"Unexpected ResilTraceProbe output: {text!r}")

    json_start = idx + len("result=")
    try:
        obj, _ = decoder.raw_decode(text, json_start)
    except json.JSONDecodeError as exc:
        raise ProbeError(f"Invalid JSON in ResilTraceProbe output: {exc}") from exc

    if not isinstance(obj, dict):
        raise ProbeError(f"Expected JSON object from probe, got {type(obj).__name__}")
    return obj


class InstrumentationAdapter:
    """Communicates with a debuggable app's ResilTraceProbe ContentProvider over ADB."""

    def __init__(self, adb: AdbClient, package: str, authority: str | None = None) -> None:
        self.adb = adb
        self.package = package
        self.authority = authority or f"{package}.resiltrace.probe"

    def ensure_debuggable(self, serial: str) -> None:
        if not self.adb.is_package_debuggable(serial, self.package):
            raise ProbeError(
                f"Package '{self.package}' is not debuggable; refusing instrumentation probe."
            )

    def call(
        self, serial: str, method: str, arg: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Invoke a ResilTraceProbe method over `content call` and decode JSON."""
        self.ensure_debuggable(serial)
        arg_json = json.dumps(arg or {})
        escaped_arg = arg_json.replace('"', '\\"')
        cmd = (
            f"content call --uri content://{self.authority} "
            f'--method {method} --arg "{escaped_arg}"'
        )
        proc = self.adb.run(["shell", cmd], serial=serial, timeout=15.0, check=False)
        if proc.returncode != 0:
            raise ProbeError(
                f"ResilTraceProbe call '{method}' failed: {proc.stderr or proc.stdout}"
            )
        return parse_content_call_output(proc.stdout)

    def inspect_snapshot(self, serial: str, client_id: str | None = None) -> dict[str, Any]:
        """Fetch combined local DB and sync outbox snapshot from the debug probe."""
        arg = {"client_id": client_id} if client_id else {}
        return self.call(serial, "inspect_state", arg)
