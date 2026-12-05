"""Android device discovery, ADB transport, emulator console, and capability probing."""

from resiltrace.devices.adb import AdbClient, AdbCommandError, AdbDeviceRecord
from resiltrace.devices.capabilities import probe_capabilities
from resiltrace.devices.emulator import EmulatorConsole, EmulatorConsoleError, parse_emulator_port
from resiltrace.devices.manager import DeviceManager, DeviceSelectionError

__all__ = [
    "AdbClient",
    "AdbCommandError",
    "AdbDeviceRecord",
    "DeviceManager",
    "DeviceSelectionError",
    "EmulatorConsole",
    "EmulatorConsoleError",
    "parse_emulator_port",
    "probe_capabilities",
]
