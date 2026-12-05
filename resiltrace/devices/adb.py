"""Subprocess wrapper around Android Debug Bridge (adb)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class AdbCommandError(RuntimeError):
    """Raised when an adb command fails or times out."""

    def __init__(self, command: list[str], returncode: int, stderr: str) -> None:
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(
            f"adb command failed (exit={returncode}): {' '.join(command)}\n{stderr.strip()}"
        )


@dataclass(frozen=True)
class AdbDeviceRecord:
    """Single row parsed from `adb devices -l`."""

    serial: str
    state: str
    model: str = "unknown"
    product: str = ""
    transport_id: str = ""

    @property
    def is_online(self) -> bool:
        return self.state == "device"


def find_adb_binary() -> str:
    """Resolve adb from PATH or ANDROID_SDK_ROOT / ANDROID_HOME / default Windows SDK."""
    on_path = shutil.which("adb")
    if on_path:
        return on_path

    candidates: list[Path] = []
    for env_var in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        val = os.environ.get(env_var)
        if val:
            exe = "adb.exe" if os.name == "nt" else "adb"
            candidates.append(Path(val) / "platform-tools" / exe)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidates.append(Path(local_app_data) / "Android" / "Sdk" / "platform-tools" / "adb.exe")

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return "adb"


def parse_adb_devices_output(output: str) -> list[AdbDeviceRecord]:
    """Parse `adb devices -l` stdout into structured records."""
    records: list[AdbDeviceRecord] = []
    for raw_line in output.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        kv: dict[str, str] = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                kv[key] = value
        records.append(
            AdbDeviceRecord(
                serial=serial,
                state=state,
                model=kv.get("model", "unknown"),
                product=kv.get("product", ""),
                transport_id=kv.get("transport_id", ""),
            )
        )
    return records


class AdbClient:
    """Thin, explicit ADB transport with per-call timeouts and error surfacing."""

    def __init__(self, adb_path: str | None = None) -> None:
        self.adb_path = adb_path or find_adb_binary()

    def run(
        self,
        args: list[str],
        *,
        serial: str | None = None,
        timeout: float = 20.0,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [self.adb_path]
        if serial:
            cmd.extend(["-s", serial])
        cmd.extend(args)

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AdbCommandError(cmd, -1, f"Timed out after {timeout}s") from exc
        except FileNotFoundError as exc:
            raise AdbCommandError(cmd, -1, f"adb binary not found at '{self.adb_path}'") from exc

        if check and proc.returncode != 0:
            raise AdbCommandError(cmd, proc.returncode, proc.stderr or proc.stdout)
        return proc

    def run_bytes(
        self,
        args: list[str],
        *,
        serial: str,
        timeout: float = 20.0,
    ) -> bytes:
        """Run an ADB command returning binary stdout (e.g., `exec-out screencap -p`)."""
        cmd = [self.adb_path, "-s", serial, *args]
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        if proc.returncode != 0:
            stderr = proc.stderr.decode("utf-8", errors="replace")
            raise AdbCommandError(cmd, proc.returncode, stderr)
        return proc.stdout

    def list_devices(self) -> list[AdbDeviceRecord]:
        proc = self.run(["devices", "-l"], timeout=10.0)
        return parse_adb_devices_output(proc.stdout)

    def shell(
        self, serial: str, shell_cmd: str, *, timeout: float = 20.0, check: bool = True
    ) -> str:
        proc = self.run(["shell", shell_cmd], serial=serial, timeout=timeout, check=check)
        return proc.stdout.strip()

    def getprop(self, serial: str, prop: str) -> str:
        return self.shell(serial, f"getprop {prop}", check=False)

    def pidof(self, serial: str, package: str) -> int | None:
        out = self.shell(serial, f"pidof -s {package}", check=False)
        if not out:
            return None
        match = re.search(r"\d+", out)
        return int(match.group(0)) if match else None

    def is_package_installed(self, serial: str, package: str) -> bool:
        out = self.shell(serial, f"pm path {package}", check=False)
        return out.startswith("package:")

    def is_package_debuggable(self, serial: str, package: str) -> bool:
        out = self.shell(serial, f"dumpsys package {package}", check=False)
        return "DEBUGGABLE" in out

    def install_apk(self, serial: str, apk_path: Path) -> None:
        self.run(["install", "-r", "-t", str(apk_path)], serial=serial, timeout=120.0)

    def clear_app_data(self, serial: str, package: str) -> None:
        self.shell(serial, f"pm clear {package}")

    def launch_app(self, serial: str, package: str, activity: str | None = None) -> None:
        if activity:
            component = activity if "/" in activity else f"{package}/{activity}"
            self.shell(serial, f"am start -W -n {component}")
            return
        self.shell(serial, f"monkey -p {package} -c android.intent.category.LAUNCHER 1")

    def force_stop(self, serial: str, package: str) -> None:
        self.shell(serial, f"am force-stop {package}")

    def kill_background(self, serial: str, package: str) -> None:
        self.shell(serial, f"am kill {package}")

    def push_file(self, serial: str, local_path: Path, remote_path: str) -> None:
        self.run(["push", str(local_path), remote_path], serial=serial, timeout=30.0)

    def pull_file(self, serial: str, remote_path: str, local_path: Path) -> None:
        self.run(["pull", remote_path, str(local_path)], serial=serial, timeout=30.0)
