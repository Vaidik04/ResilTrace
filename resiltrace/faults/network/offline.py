"""OfflineLab network failure controller (ADB connectivity + Emulator Console shaping)."""

from __future__ import annotations

import threading
from typing import Any

from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import DeviceCapabilities
from resiltrace.core.scheduler import ScheduledTransition
from resiltrace.devices.adb import AdbClient
from resiltrace.devices.emulator import EmulatorConsole, parse_emulator_port
from resiltrace.faults.base import FaultController, FaultHandle, SupportCheck
from resiltrace.faults.network.profiles import NetworkProfile, resolve_network_profile


class _IntermittentRunner:
    """Executes a deterministic seeded connectivity schedule in a background thread."""

    def __init__(
        self,
        adb: AdbClient,
        serial: str,
        schedule: list[ScheduledTransition],
        ctx: ExecutionContext,
    ) -> None:
        self._adb = adb
        self._serial = serial
        self._schedule = schedule
        self._ctx = ctx
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=self._run, name="resiltrace-intermittent", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        prev_offset_ms = 0
        for item in self._schedule:
            wait_sec = max(0.0, (item.offset_ms - prev_offset_ms) / 1000.0)
            if self._stop.wait(timeout=wait_sec):
                break
            prev_offset_ms = item.offset_ms
            enable = item.target_state == "online"
            cmd = "svc wifi enable" if enable else "svc wifi disable"
            self._adb.shell(self._serial, cmd, check=False)
            self._ctx.network_events.append(
                {
                    "offset_ms": self._ctx.timeline.elapsed_seconds * 1000,
                    "scheduled_offset_ms": item.offset_ms,
                    "state": item.target_state,
                    "source": "intermittent_scheduler",
                }
            )
            self._ctx.timeline.emit(
                "fault",
                f"Intermittent network -> {item.target_state}",
                details={"scheduled_offset_ms": item.offset_ms},
            )


class OfflineLabController(FaultController):
    """Network disconnection, latency, bandwidth, and intermittent connectivity controller."""

    module_name = "offline"

    def __init__(self, adb: AdbClient) -> None:
        self.adb = adb

    def check_support(
        self, caps: DeviceCapabilities, profile: str, params: dict[str, Any]
    ) -> SupportCheck:
        try:
            resolved = resolve_network_profile(profile, params)
        except ValueError as exc:
            return SupportCheck(supported=False, reason=str(exc))

        needs_shaping = resolved.delay_spec != "none" or resolved.speed_spec != "full"
        if needs_shaping and not caps.emulator_console_available:
            return SupportCheck(
                supported=False,
                reason=(
                    f"Network profile '{resolved.name}' requires emulator console latency/speed "
                    f"shaping, which is unavailable on '{caps.serial}'."
                ),
            )
        return SupportCheck(supported=True)

    def prepare(
        self, ctx: ExecutionContext, profile: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        serial = ctx.capabilities.serial
        wifi_on = self.adb.shell(serial, "settings get global wifi_on", check=False)
        mobile_on = self.adb.shell(serial, "settings get global mobile_data", check=False)
        return {
            "wifi_enabled": wifi_on.strip() != "0",
            "mobile_data_enabled": mobile_on.strip() != "0",
            "emulator_console": ctx.capabilities.emulator_console_available,
        }

    def apply(
        self,
        ctx: ExecutionContext,
        profile: str,
        params: dict[str, Any],
        baseline: dict[str, Any],
    ) -> FaultHandle:
        resolved = resolve_network_profile(profile, params)
        serial = ctx.capabilities.serial

        self._apply_connectivity(serial, resolved)
        self._apply_emulator_shaping(ctx.capabilities, resolved)

        runner: _IntermittentRunner | None = None
        if resolved.intermittent:
            schedule = ctx.scheduler.build_intermittent_schedule(
                resolved.duration_seconds,
                min_phase_ms=resolved.min_phase_ms,
                max_phase_ms=resolved.max_phase_ms,
            )
            runner = _IntermittentRunner(self.adb, serial, schedule, ctx)
            runner.start()

        ctx.network_events.append(
            {
                "offset_ms": int(ctx.timeline.elapsed_seconds * 1000),
                "profile": resolved.name,
                "wifi_enabled": resolved.wifi_enabled,
                "mobile_data_enabled": resolved.mobile_data_enabled,
                "delay_spec": resolved.delay_spec,
                "speed_spec": resolved.speed_spec,
                "intermittent": resolved.intermittent,
            }
        )
        return FaultHandle(
            module=self.module_name,
            profile=resolved.name,
            baseline=baseline,
            metadata={"runner": runner},
        )

    def restore(self, ctx: ExecutionContext, handle: FaultHandle) -> None:
        runner = handle.metadata.get("runner")
        if isinstance(runner, _IntermittentRunner):
            runner.stop()

        serial = ctx.capabilities.serial
        wifi_base = bool(handle.baseline.get("wifi_enabled", True))
        mobile_base = bool(handle.baseline.get("mobile_data_enabled", True))

        if ctx.capabilities.emulator_console_available:
            port = parse_emulator_port(serial)
            if port is not None:
                console = EmulatorConsole(port)
                console.set_network_delay("none")
                console.set_network_speed("full")
                console.set_gsm_data("on" if mobile_base else "off")

        self.adb.shell(serial, "svc wifi enable" if wifi_base else "svc wifi disable", check=False)
        self.adb.shell(
            serial, "svc data enable" if mobile_base else "svc data disable", check=False
        )
        ctx.network_events.append(
            {
                "offset_ms": int(ctx.timeline.elapsed_seconds * 1000),
                "profile": "restored",
                "wifi_enabled": wifi_base,
                "mobile_data_enabled": mobile_base,
            }
        )

    def verify_restored(self, ctx: ExecutionContext, handle: FaultHandle) -> bool:
        serial = ctx.capabilities.serial
        wifi_now = self.adb.shell(serial, "settings get global wifi_on", check=False).strip()
        mobile_now = self.adb.shell(
            serial, "settings get global mobile_data", check=False
        ).strip()
        expected_wifi = "1" if handle.baseline.get("wifi_enabled", True) else "0"
        expected_mobile = "1" if handle.baseline.get("mobile_data_enabled", True) else "0"
        return (wifi_now in (expected_wifi, "null", "")) and (
            mobile_now in (expected_mobile, "null", "")
        )

    def _apply_connectivity(self, serial: str, profile: NetworkProfile) -> None:
        self.adb.shell(
            serial,
            "svc wifi enable" if profile.wifi_enabled else "svc wifi disable",
            check=False,
        )
        self.adb.shell(
            serial,
            "svc data enable" if profile.mobile_data_enabled else "svc data disable",
            check=False,
        )

    def _apply_emulator_shaping(self, caps: DeviceCapabilities, profile: NetworkProfile) -> None:
        if not caps.emulator_console_available:
            return
        port = parse_emulator_port(caps.serial)
        if port is None:
            return
        console = EmulatorConsole(port)
        console.set_gsm_data(profile.gsm_data)
        console.set_network_delay(profile.delay_spec)
        console.set_network_speed(profile.speed_spec)
