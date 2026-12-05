"""LifecycleLab controller: activity recreation, backgrounding, process kill, and force-stop."""

from __future__ import annotations

import time
from typing import Any

from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import DeviceCapabilities
from resiltrace.devices.adb import AdbClient
from resiltrace.faults.base import FaultController, FaultHandle, SupportCheck

SUPPORTED_MODES = {
    "activity_recreate",
    "orientation_change",
    "background_foreground",
    "process_kill",
    "force_stop",
}


class LifecycleLabController(FaultController):
    """Simulates Android lifecycle transitions without conflating process death and force-stop."""

    module_name = "lifecycle"

    def __init__(self, adb: AdbClient) -> None:
        self.adb = adb

    def check_support(
        self, caps: DeviceCapabilities, profile: str, params: dict[str, Any]
    ) -> SupportCheck:
        mode = profile or str(params.get("mode", ""))
        if mode not in SUPPORTED_MODES:
            return SupportCheck(
                supported=False,
                reason=f"Unsupported lifecycle profile '{mode}'. Valid: {sorted(SUPPORTED_MODES)}",
            )
        return SupportCheck(supported=True)

    def prepare(
        self, ctx: ExecutionContext, profile: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        serial = ctx.capabilities.serial
        accel = self.adb.shell(serial, "settings get system accelerometer_rotation", check=False)
        rot = self.adb.shell(serial, "settings get system user_rotation", check=False)
        return {
            "accelerometer_rotation": accel.strip() or "1",
            "user_rotation": rot.strip() or "0",
        }

    def apply(
        self,
        ctx: ExecutionContext,
        profile: str,
        params: dict[str, Any],
        baseline: dict[str, Any],
    ) -> FaultHandle:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package
        dwell = float(params.get("dwell_seconds", 1.5))

        if profile in ("activity_recreate", "orientation_change"):
            self.adb.shell(serial, "settings put system accelerometer_rotation 0", check=False)
            self.adb.shell(serial, "settings put system user_rotation 1", check=False)
            time.sleep(dwell)
            if profile == "activity_recreate":
                self.adb.shell(serial, "settings put system user_rotation 0", check=False)
        elif profile == "background_foreground":
            self.adb.shell(serial, "input keyevent KEYCODE_HOME", check=False)
            time.sleep(dwell)
            self.adb.launch_app(serial, package, ctx.spec.app.activity)
        elif profile == "process_kill":
            # Background the app first so `am kill` behaves like LMK process reclamation.
            self.adb.shell(serial, "input keyevent KEYCODE_HOME", check=False)
            time.sleep(0.5)
            self.adb.kill_background(serial, package)
            time.sleep(dwell)
            self.adb.launch_app(serial, package, ctx.spec.app.activity)
        elif profile == "force_stop":
            self.adb.force_stop(serial, package)
            time.sleep(dwell)
            self.adb.launch_app(serial, package, ctx.spec.app.activity)

        ctx.device_events.append(
            {
                "offset_ms": int(ctx.timeline.elapsed_seconds * 1000),
                "module": "lifecycle",
                "profile": profile,
                "pid_after": self.adb.pidof(serial, package),
            }
        )
        return FaultHandle(module=self.module_name, profile=profile, baseline=baseline)

    def restore(self, ctx: ExecutionContext, handle: FaultHandle) -> None:
        if handle.profile in ("activity_recreate", "orientation_change"):
            serial = ctx.capabilities.serial
            rot = str(handle.baseline.get("user_rotation", "0"))
            accel = str(handle.baseline.get("accelerometer_rotation", "1"))
            self.adb.shell(serial, f"settings put system user_rotation {rot}", check=False)
            self.adb.shell(
                serial, f"settings put system accelerometer_rotation {accel}", check=False
            )
