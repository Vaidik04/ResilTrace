"""PowerLab controller: Doze mode, App Standby, and background execution restrictions."""

from __future__ import annotations

from typing import Any

from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import DeviceCapabilities
from resiltrace.devices.adb import AdbClient
from resiltrace.faults.base import FaultController, FaultHandle, SupportCheck

SUPPORTED_PROFILES = {"doze", "app_standby", "background_deny"}


class PowerLabController(FaultController):
    """Forces Android power-saving states and cleanly resets battery/idle overrides."""

    module_name = "power"

    def __init__(self, adb: AdbClient) -> None:
        self.adb = adb

    def check_support(
        self, caps: DeviceCapabilities, profile: str, params: dict[str, Any]
    ) -> SupportCheck:
        if profile not in SUPPORTED_PROFILES:
            return SupportCheck(
                supported=False,
                reason=(
                    f"Unsupported power profile '{profile}'. "
                    f"Valid: {sorted(SUPPORTED_PROFILES)}"
                ),
            )
        if not caps.doze_supported:
            return SupportCheck(
                supported=False,
                reason=f"Device API {caps.api_level} does not support Doze/App Standby (<23).",
            )
        return SupportCheck(supported=True)

    def prepare(
        self, ctx: ExecutionContext, profile: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        return {"package": ctx.spec.app.package, "profile": profile}

    def apply(
        self,
        ctx: ExecutionContext,
        profile: str,
        params: dict[str, Any],
        baseline: dict[str, Any],
    ) -> FaultHandle:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package

        if profile == "doze":
            self.adb.shell(serial, "dumpsys battery unplug", check=False)
            self.adb.shell(serial, "dumpsys deviceidle force-idle", check=False)
        elif profile == "app_standby":
            self.adb.shell(serial, f"am set-inactive {package} true", check=False)
        elif profile == "background_deny":
            self.adb.shell(
                serial, f"cmd appops set {package} RUN_IN_BACKGROUND deny", check=False
            )

        ctx.device_events.append(
            {
                "offset_ms": int(ctx.timeline.elapsed_seconds * 1000),
                "module": "power",
                "profile": profile,
            }
        )
        return FaultHandle(module=self.module_name, profile=profile, baseline=baseline)

    def restore(self, ctx: ExecutionContext, handle: FaultHandle) -> None:
        serial = ctx.capabilities.serial
        package = str(handle.baseline.get("package", ctx.spec.app.package))

        if handle.profile == "doze":
            self.adb.shell(serial, "dumpsys deviceidle unforce", check=False)
            self.adb.shell(serial, "dumpsys battery reset", check=False)
        elif handle.profile == "app_standby":
            self.adb.shell(serial, f"am set-inactive {package} false", check=False)
        elif handle.profile == "background_deny":
            self.adb.shell(
                serial, f"cmd appops set {package} RUN_IN_BACKGROUND allow", check=False
            )
