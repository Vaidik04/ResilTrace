"""Fault module registry and emergency device cleanup."""

from __future__ import annotations

from resiltrace.devices.adb import AdbClient
from resiltrace.devices.emulator import EmulatorConsole, parse_emulator_port
from resiltrace.faults.base import FaultController
from resiltrace.faults.lifecycle import LifecycleLabController
from resiltrace.faults.network import OfflineLabController
from resiltrace.faults.permissions import PermissionLabController
from resiltrace.faults.power import PowerLabController


def build_fault_registry(adb: AdbClient) -> dict[str, FaultController]:
    """Instantiate built-in fault controllers indexed by scenario module name."""
    controllers: list[FaultController] = [
        OfflineLabController(adb),
        LifecycleLabController(adb),
        PowerLabController(adb),
        PermissionLabController(adb),
    ]
    return {c.module_name: c for c in controllers}


def emergency_restore_device(adb: AdbClient, serial: str) -> list[str]:
    """Best-effort manual reset for network, emulator console, Doze, battery, and rotation."""
    actions: list[str] = []
    port = parse_emulator_port(serial)
    if port is not None:
        console = EmulatorConsole(port)
        if console.is_reachable():
            console.set_network_delay("none")
            console.set_network_speed("full")
            console.set_gsm_data("on")
            actions.append(f"Reset emulator console {port} network delay/speed and GSM data")

    adb.shell(serial, "svc wifi enable", check=False)
    adb.shell(serial, "svc data enable", check=False)
    actions.append("Enabled Wi-Fi and mobile data via svc")

    adb.shell(serial, "dumpsys deviceidle unforce", check=False)
    adb.shell(serial, "dumpsys battery reset", check=False)
    actions.append("Cleared Doze force-idle and battery spoof")

    adb.shell(serial, "settings put system accelerometer_rotation 1", check=False)
    actions.append("Restored accelerometer auto-rotation")
    return actions
