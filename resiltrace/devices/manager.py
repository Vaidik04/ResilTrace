"""High-level device discovery, explicit target resolution, and app lifecycle helper."""

from __future__ import annotations

from pathlib import Path

from resiltrace.core.models import AppConfig, DeviceCapabilities, InstallMode
from resiltrace.devices.adb import AdbClient, AdbDeviceRecord
from resiltrace.devices.capabilities import probe_capabilities


class DeviceSelectionError(RuntimeError):
    """Raised when no target device or an ambiguous multi-device setup is detected."""


class DeviceManager:
    """Coordinates device lookup, safety checks, and APK deployment."""

    def __init__(self, adb: AdbClient | None = None) -> None:
        self.adb = adb or AdbClient()

    def list_online_devices(self) -> list[AdbDeviceRecord]:
        return [d for d in self.adb.list_devices() if d.is_online]

    def resolve_device(self, requested_serial: str | None = None) -> DeviceCapabilities:
        """Select the explicit device serial or fail loudly if ambiguous."""
        online = self.list_online_devices()
        if requested_serial:
            matches = [d for d in online if d.serial == requested_serial]
            if not matches:
                available = ", ".join(d.serial for d in online) or "none"
                raise DeviceSelectionError(
                    f"Requested device '{requested_serial}' is not online (available: {available})."
                )
            return probe_capabilities(self.adb, requested_serial)

        if not online:
            raise DeviceSelectionError(
                "No online Android devices or emulators detected. Start an AVD or connect via ADB."
            )
        if len(online) > 1:
            serials = ", ".join(d.serial for d in online)
            raise DeviceSelectionError(
                f"Multiple devices online ({serials}). Pass --device <serial> to target one."
            )
        return probe_capabilities(self.adb, online[0].serial)

    def prepare_app(self, serial: str, app: AppConfig, resolved_apk: Path | None) -> None:
        """Install APK according to install_mode and optionally clear existing app data."""
        installed = self.adb.is_package_installed(serial, app.package)
        if app.install_mode == InstallMode.ALWAYS:
            if not resolved_apk:
                raise DeviceSelectionError("app.install_mode=always requires 'app.apk' path.")
            self.adb.install_apk(serial, resolved_apk)
        elif app.install_mode == InstallMode.IF_MISSING and not installed:
            if not resolved_apk:
                raise DeviceSelectionError(
                    f"Package '{app.package}' not installed on {serial} and no 'app.apk' provided."
                )
            self.adb.install_apk(serial, resolved_apk)

        if app.clear_data_before_run:
            self.adb.clear_app_data(serial, app.package)
