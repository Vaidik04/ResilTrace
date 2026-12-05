"""Unit tests for OfflineLab profiles, capability checks, and restore logic."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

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
from resiltrace.faults.network.offline import OfflineLabController


def _make_ctx(tmp_path: Path, caps: DeviceCapabilities) -> ExecutionContext:
    spec = ScenarioSpec(
        app=AppConfig(package="com.example.app"),
        scenario=ScenarioDefinition(
            id="net-test",
            steps=[ScenarioStep(id="s1", action="app.launch")],
        ),
    )
    timeline = TimelineRecorder()
    return ExecutionContext(
        run_id="run-1",
        spec=spec,
        scenario_dir=tmp_path,
        artifacts_dir=tmp_path,
        capabilities=caps,
        timeline=timeline,
        scheduler=SeededScheduler(seed=1042),
        cleanup=CleanupStack(timeline),
    )


def test_physical_device_rejects_latency_shaping(tmp_path: Path) -> None:
    adb = MagicMock()
    ctrl = OfflineLabController(adb)
    caps = DeviceCapabilities(
        serial="R5CX1234", is_emulator=False, emulator_console_available=False
    )

    assert ctrl.check_support(caps, "airplane_disconnect", {}).supported is True
    res = ctrl.check_support(caps, "high_latency", {})
    assert res.supported is False
    assert "emulator console" in res.reason.lower()


def test_offline_apply_and_restore_restores_baseline(tmp_path: Path) -> None:
    adb = MagicMock()
    adb.shell.side_effect = [
        "1",  # prepare wifi_on
        "1",  # prepare mobile_data
        "",   # apply svc wifi disable
        "",   # apply svc data disable
        "",   # restore svc wifi enable
        "",   # restore svc data enable
        "1",  # verify wifi_on
        "1",  # verify mobile_data
    ]
    caps = DeviceCapabilities(
        serial="emulator-5554",
        is_emulator=True,
        emulator_console_available=True,
    )
    ctx = _make_ctx(tmp_path, caps)
    ctrl = OfflineLabController(adb)

    with patch("resiltrace.faults.network.offline.EmulatorConsole") as mock_console_cls:
        console = mock_console_cls.return_value
        baseline = ctrl.prepare(ctx, "airplane_disconnect", {})
        handle = ctrl.apply(ctx, "airplane_disconnect", {}, baseline)
        ctrl.restore(ctx, handle)
        assert ctrl.verify_restored(ctx, handle) is True

    console.set_gsm_data.assert_any_call("off")
    console.set_gsm_data.assert_any_call("on")
    console.set_network_delay.assert_called_with("none")
    console.set_network_speed.assert_called_with("full")
