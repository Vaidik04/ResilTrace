"""Unit tests for LifecycleLab, PowerLab, PermissionLab, and emergency cleanup."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from resiltrace.core.context import CleanupStack, ExecutionContext
from resiltrace.core.events import TimelineRecorder
from resiltrace.core.models import (
    AppConfig,
    DeviceCapabilities,
    ScenarioDefinition,
    ScenarioSpec,
    ScenarioStep,
)
from resiltrace.core.scheduler import SeededScheduler
from resiltrace.faults.lifecycle import LifecycleLabController
from resiltrace.faults.permissions import PermissionLabController
from resiltrace.faults.power import PowerLabController
from resiltrace.faults.registry import build_fault_registry, emergency_restore_device


def _ctx(tmp_path: Path, api_level: int = 34) -> ExecutionContext:
    spec = ScenarioSpec(
        app=AppConfig(package="com.example.notes"),
        scenario=ScenarioDefinition(
            id="labs-test",
            steps=[ScenarioStep(id="s1", action="app.launch")],
        ),
    )
    timeline = TimelineRecorder()
    return ExecutionContext(
        run_id="r1",
        spec=spec,
        scenario_dir=tmp_path,
        artifacts_dir=tmp_path,
        capabilities=DeviceCapabilities(serial="emulator-5554", api_level=api_level),
        timeline=timeline,
        scheduler=SeededScheduler(seed=7),
        cleanup=CleanupStack(timeline),
    )


def test_lifecycle_process_kill_backgrounds_before_am_kill(tmp_path: Path) -> None:
    adb = MagicMock()
    ctrl = LifecycleLabController(adb)
    ctx = _ctx(tmp_path)

    base = ctrl.prepare(ctx, "process_kill", {})
    ctrl.apply(ctx, "process_kill", {"dwell_seconds": 0.01}, base)

    adb.shell.assert_any_call("emulator-5554", "input keyevent KEYCODE_HOME", check=False)
    adb.kill_background.assert_called_once_with("emulator-5554", "com.example.notes")
    adb.launch_app.assert_called_once()


def test_power_doze_unplugs_and_resets_battery(tmp_path: Path) -> None:
    adb = MagicMock()
    ctrl = PowerLabController(adb)
    ctx = _ctx(tmp_path)

    base = ctrl.prepare(ctx, "doze", {})
    handle = ctrl.apply(ctx, "doze", {}, base)
    ctrl.restore(ctx, handle)

    adb.shell.assert_any_call("emulator-5554", "dumpsys battery unplug", check=False)
    adb.shell.assert_any_call("emulator-5554", "dumpsys deviceidle force-idle", check=False)
    adb.shell.assert_any_call("emulator-5554", "dumpsys deviceidle unforce", check=False)
    adb.shell.assert_any_call("emulator-5554", "dumpsys battery reset", check=False)


def test_permission_revoke_restores_original_grant(tmp_path: Path) -> None:
    adb = MagicMock()
    adb.shell.return_value = "android.permission.CAMERA: granted=true"
    ctrl = PermissionLabController(adb)
    ctx = _ctx(tmp_path)

    params = {"permission": "android.permission.CAMERA"}
    assert ctrl.check_support(ctx.capabilities, "revoke", params).supported is True
    base = ctrl.prepare(ctx, "revoke", params)
    handle = ctrl.apply(ctx, "revoke", params, base)
    ctrl.restore(ctx, handle)

    adb.shell.assert_any_call(
        "emulator-5554", "pm revoke com.example.notes android.permission.CAMERA", check=False
    )
    adb.shell.assert_any_call(
        "emulator-5554", "pm grant com.example.notes android.permission.CAMERA", check=False
    )


def test_registry_and_emergency_restore() -> None:
    adb = MagicMock()
    reg = build_fault_registry(adb)
    assert set(reg) == {"offline", "lifecycle", "power", "permissions"}

    actions = emergency_restore_device(adb, "R5CX123456")
    assert len(actions) == 3
    adb.shell.assert_any_call("R5CX123456", "svc wifi enable", check=False)
    adb.shell.assert_any_call("R5CX123456", "dumpsys battery reset", check=False)
