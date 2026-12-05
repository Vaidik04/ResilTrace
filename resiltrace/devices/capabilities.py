"""Runtime device capability probing."""

from __future__ import annotations

from resiltrace.core.models import DeviceCapabilities
from resiltrace.devices.adb import AdbClient
from resiltrace.devices.emulator import EmulatorConsole, parse_emulator_port


def probe_capabilities(adb: AdbClient, serial: str) -> DeviceCapabilities:
    """Inspect a connected device to determine which ResilTrace labs/faults are supported."""
    model = adb.getprop(serial, "ro.product.model") or "unknown"
    sdk_raw = adb.getprop(serial, "ro.build.version.sdk")
    api_level = int(sdk_raw) if sdk_raw.isdigit() else 0
    android_version = adb.getprop(serial, "ro.build.version.release") or "unknown"
    qemu = adb.getprop(serial, "ro.kernel.qemu")
    hardware = adb.getprop(serial, "ro.hardware")

    emu_port = parse_emulator_port(serial)
    is_emulator = bool(emu_port is not None or qemu == "1" or "ranchu" in hardware)

    id_out = adb.shell(serial, "id", check=False)
    su_out = adb.shell(serial, "which su", check=False)
    is_rooted = "uid=0" in id_out or bool(su_out)

    console_available = False
    notes: list[str] = []
    if is_emulator and emu_port is not None:
        console_available = EmulatorConsole(emu_port).is_reachable()
        if not console_available:
            notes.append(
                f"Emulator console port {emu_port} unreachable or missing auth token; "
                "latency/bandwidth shaping will report UNSUPPORTED."
            )
    elif not is_emulator:
        notes.append(
            "Physical device detected: emulator latency/bandwidth shaping is UNSUPPORTED; "
            "connectivity toggle (svc wifi/data), Doze, lifecycle, and permissions use ADB."
        )

    return DeviceCapabilities(
        serial=serial,
        model=model,
        api_level=api_level,
        android_version=android_version,
        is_emulator=is_emulator,
        is_rooted=is_rooted,
        emulator_console_available=console_available,
        connectivity_toggle_supported=True,
        airplane_mode_supported=is_emulator or is_rooted,
        doze_supported=api_level == 0 or api_level >= 23,
        runtime_permissions_supported=api_level == 0 or api_level >= 23,
        notes=notes,
    )
