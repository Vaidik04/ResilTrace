"""PermissionLab controller: runtime permission grant/revoke/restore."""

from __future__ import annotations

from typing import Any

from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import DeviceCapabilities
from resiltrace.devices.adb import AdbClient
from resiltrace.faults.base import FaultController, FaultHandle, SupportCheck

SUPPORTED_PROFILES = {"revoke", "grant"}


class PermissionLabController(FaultController):
    """Mutates Android runtime permissions while preserving pre-run grant state."""

    module_name = "permissions"

    def __init__(self, adb: AdbClient) -> None:
        self.adb = adb

    def check_support(
        self, caps: DeviceCapabilities, profile: str, params: dict[str, Any]
    ) -> SupportCheck:
        if profile not in SUPPORTED_PROFILES:
            return SupportCheck(
                supported=False,
                reason=f"Unsupported permission profile '{profile}'. Valid: revoke, grant",
            )
        if not params.get("permission"):
            return SupportCheck(
                supported=False,
                reason=(
                    "PermissionLab steps require params.permission "
                    "(e.g. android.permission.CAMERA)."
                ),
            )
        if not caps.runtime_permissions_supported:
            return SupportCheck(
                supported=False,
                reason=f"Runtime permissions require API >= 23 (found {caps.api_level}).",
            )
        return SupportCheck(supported=True)

    def prepare(
        self, ctx: ExecutionContext, profile: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package
        perm = str(params["permission"])
        dump = self.adb.shell(serial, f"dumpsys package {package}", check=False)
        was_granted = f"{perm}: granted=true" in dump
        return {"permission": perm, "was_granted": was_granted}

    def apply(
        self,
        ctx: ExecutionContext,
        profile: str,
        params: dict[str, Any],
        baseline: dict[str, Any],
    ) -> FaultHandle:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package
        perm = str(params["permission"])
        cmd = f"pm revoke {package} {perm}" if profile == "revoke" else f"pm grant {package} {perm}"
        self.adb.shell(serial, cmd, check=False)
        ctx.device_events.append(
            {
                "offset_ms": int(ctx.timeline.elapsed_seconds * 1000),
                "module": "permissions",
                "profile": profile,
                "permission": perm,
            }
        )
        return FaultHandle(module=self.module_name, profile=profile, baseline=baseline)

    def restore(self, ctx: ExecutionContext, handle: FaultHandle) -> None:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package
        perm = str(handle.baseline["permission"])
        was_granted = bool(handle.baseline.get("was_granted", False))
        cmd = f"pm grant {package} {perm}" if was_granted else f"pm revoke {package} {perm}"
        self.adb.shell(serial, cmd, check=False)
