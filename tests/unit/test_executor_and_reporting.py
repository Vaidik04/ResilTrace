"""End-to-end mocked tests for ScenarioExecutor and HTML/JSON report output."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import httpx

from resiltrace.adapters.backend import BackendFixtureAdapter
from resiltrace.adapters.instrumentation import InstrumentationAdapter
from resiltrace.adapters.ui_base import UIRunResult
from resiltrace.core.executor import ScenarioExecutor
from resiltrace.core.models import (
    BackendFixtureConfig,
    DeviceCapabilities,
    VerdictStatus,
)
from resiltrace.core.scenario import load_scenario
from resiltrace.reporting.json_report import load_json_report


class _StubUiAdapter:
    name = "maestro"

    def check_available(self) -> tuple[bool, str]:
        return True, "ok"

    def run_flow(
        self,
        serial: str,
        flow_path: Path,
        params: dict[str, str],
        artifacts_dir: Path,
        timeout_seconds: float,
    ) -> UIRunResult:
        return UIRunResult(
            success=True, driver="maestro", flow_path=str(flow_path), duration_seconds=0.1
        )


def _write_demo_scenario(tmp_path: Path) -> Path:
    flows = tmp_path / "flows"
    flows.mkdir()
    (flows / "create-note.yaml").write_text(
        "appId: com.resiltrace.offlinenotes\n", encoding="utf-8"
    )
    scenario_file = tmp_path / "offline-create.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.resiltrace.offlinenotes
  install_mode: never
  clear_data_before_run: false
driver:
  type: maestro
  flows_dir: ./flows
probes:
  instrumentation:
    enabled: true
  backend_fixture:
    base_url: http://127.0.0.1:8787
scenario:
  id: offline-create-demo
  seed: 1042
  steps:
    - id: launch
      action: app.launch
    - id: offline
      action: fault.inject
      module: offline
      profile: airplane_disconnect
    - id: create
      action: ui.run
      flow: create-note.yaml
    - id: check_outbox_pending
      action: assert
      adapter: instrumentation
      check: outbox.pendingCount == 1
    - id: restore_net
      action: fault.restore
      module: offline
    - id: wait_synced
      action: wait_for
      source: instrumentation
      condition: outbox.pendingCount == 0
      timeout_seconds: 2
      poll_interval_ms: 100
    - id: check_backend
      action: assert
      adapter: backend_fixture
      check: notes.countByClientId("note-1042") == 1
""",
        encoding="utf-8",
    )
    return scenario_file


def test_executor_pass_and_generates_reports(tmp_path: Path) -> None:
    scenario_file = _write_demo_scenario(tmp_path)
    spec = load_scenario(scenario_file)

    adb = MagicMock()
    adb.pidof.return_value = 4242
    adb.is_package_debuggable.return_value = True
    adb.shell.return_value = "1"
    adb.run.side_effect = [
        MagicMock(returncode=0, stdout=""),  # logcat -c
        MagicMock(
            returncode=0,
            stdout='Result: Bundle[{result={"outbox": {"pendingCount": 1}}}]',
        ),
        MagicMock(
            returncode=0,
            stdout='Result: Bundle[{result={"outbox": {"pendingCount": 0}}}]',
        ),
        MagicMock(returncode=0, stdout=""),  # logcat -d
    ]

    def backend_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_resiltrace/reset":
            return httpx.Response(200, json={"ok": True})
        if request.url.path == "/_resiltrace/verify":
            return httpx.Response(200, json={"client_id": "note-1042", "count": 1})
        return httpx.Response(404)

    backend = BackendFixtureAdapter(
        BackendFixtureConfig(), transport=httpx.MockTransport(backend_handler)
    )
    probe = InstrumentationAdapter(adb, "com.resiltrace.offlinenotes")

    executor = ScenarioExecutor(
        adb=adb,
        ui_adapter=_StubUiAdapter(),
        backend_adapter=backend,
        instrumentation_adapter=probe,
    )
    caps = DeviceCapabilities(
        serial="emulator-5554",
        model="Pixel_6",
        api_level=35,
        is_emulator=True,
        emulator_console_available=False,
    )
    out_dir = tmp_path / "results"
    result = executor.execute(spec, scenario_file, output_root=out_dir, capabilities=caps)

    assert result.status == VerdictStatus.PASS
    assert result.cleanup_verified is True
    assert (Path(result.artifacts_dir) / "result.json").exists()
    html_file = Path(result.artifacts_dir) / "report.html"
    assert html_file.exists()
    html_text = html_file.read_text(encoding="utf-8")
    assert "offline-create-demo" in html_text
    assert "VERIFIED" in html_text
    assert "Network Events" in html_text

    reloaded = load_json_report(Path(result.artifacts_dir) / "result.json")
    assert reloaded.seed == 1042
    backend.close()


def test_executor_detects_bug_and_runs_cleanup_on_failure(tmp_path: Path) -> None:
    scenario_file = _write_demo_scenario(tmp_path)
    spec = load_scenario(scenario_file)

    adb = MagicMock()
    adb.pidof.return_value = 4242
    adb.is_package_debuggable.return_value = True
    adb.shell.return_value = "1"
    # Simulate bug: outbox was dropped immediately (pendingCount == 0 while offline)
    adb.run.return_value = MagicMock(
        returncode=0,
        stdout='Result: Bundle[{result={"outbox": {"pendingCount": 0}}}]',
    )

    def backend_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_resiltrace/reset":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(200, json={"client_id": "note-1042", "count": 0})

    backend = BackendFixtureAdapter(
        BackendFixtureConfig(), transport=httpx.MockTransport(backend_handler)
    )
    probe = InstrumentationAdapter(adb, "com.resiltrace.offlinenotes")
    executor = ScenarioExecutor(
        adb=adb,
        ui_adapter=_StubUiAdapter(),
        backend_adapter=backend,
        instrumentation_adapter=probe,
    )
    caps = DeviceCapabilities(
        serial="emulator-5554", is_emulator=True, emulator_console_available=False
    )
    result = executor.execute(
        spec, scenario_file, output_root=tmp_path / "results", capabilities=caps
    )

    assert result.status == VerdictStatus.FAIL
    assert "check_outbox_pending" in result.diagnosis
    assert result.cleanup_verified is True
    backend.close()


def test_executor_probe_configure_calls_set_debug_mode(tmp_path: Path) -> None:
    scenario_file = tmp_path / "probe-cfg.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.resiltrace.offlinenotes
  install_mode: never
  clear_data_before_run: false
driver:
  type: none
probes:
  instrumentation:
    enabled: true
scenario:
  id: probe-cfg-test
  steps:
    - id: set_bug
      action: probe.configure
      mode: drop_outbox_on_error
""",
        encoding="utf-8",
    )
    spec = load_scenario(scenario_file)

    adb = MagicMock()
    adb.is_package_debuggable.return_value = True
    adb.run.return_value = MagicMock(
        returncode=0,
        stdout='Result: Bundle[{result={"ok": true, "mode": "drop_outbox_on_error"}}]',
    )
    probe = InstrumentationAdapter(adb, "com.resiltrace.offlinenotes")
    executor = ScenarioExecutor(adb=adb, instrumentation_adapter=probe)
    caps = DeviceCapabilities(serial="emulator-5554", is_emulator=True)

    result = executor.execute(
        spec, scenario_file, output_root=tmp_path / "results", capabilities=caps
    )
    assert result.status == VerdictStatus.PASS
    assert any("drop_outbox_on_error" in ev.message for ev in result.timeline)


def test_executor_backend_fault_applies_and_resets_on_cleanup(tmp_path: Path) -> None:
    scenario_file = tmp_path / "backend-fault.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.resiltrace.offlinenotes
  install_mode: never
  clear_data_before_run: false
driver:
  type: none
probes:
  backend_fixture:
    base_url: http://127.0.0.1:8787
    reset_before_run: false
scenario:
  id: backend-fault-test
  steps:
    - id: inject_drop
      action: backend.fault
      params:
        drop_after_commit: true
""",
        encoding="utf-8",
    )
    spec = load_scenario(scenario_file)
    fault_calls: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_resiltrace/faults":
            fault_calls.append(request.content)
            return httpx.Response(200, json={"drop_after_commit": True})
        return httpx.Response(404)

    adb = MagicMock()
    adb.run.return_value = MagicMock(returncode=0, stdout="")
    backend = BackendFixtureAdapter(
        BackendFixtureConfig(reset_before_run=False),
        transport=httpx.MockTransport(handler),
    )
    executor = ScenarioExecutor(adb=adb, backend_adapter=backend)
    caps = DeviceCapabilities(serial="emulator-5554", is_emulator=True)

    result = executor.execute(
        spec, scenario_file, output_root=tmp_path / "results", capabilities=caps
    )
    assert result.status == VerdictStatus.PASS
    assert result.cleanup_verified is True
    # Applied drop_after_commit=True, then cleared on CleanupStack
    assert len(fault_calls) == 2
    assert b"true" in fault_calls[0]
    assert b"false" in fault_calls[1]
    backend.close()


def test_junit_xml_report_maps_all_four_verdicts(tmp_path: Path) -> None:
    import xml.etree.ElementTree as ET
    from datetime import UTC, datetime

    from resiltrace.core.models import RunResult
    from resiltrace.reporting.junit_report import write_junit_report

    now = datetime.now(tz=UTC)
    caps = DeviceCapabilities(serial="emulator-5554", is_emulator=True)

    def _res(sid: str, status: VerdictStatus) -> RunResult:
        return RunResult(
            run_id=f"r-{sid}",
            scenario_id=sid,
            seed=1,
            status=status,
            diagnosis=f"diag-{status.value}",
            device=caps,
            app_package="com.resiltrace.offlinenotes",
            started_at=now,
            finished_at=now,
            duration_seconds=1.25,
            artifacts_dir=str(tmp_path),
        )

    out = write_junit_report(
        [
            _res("s-pass", VerdictStatus.PASS),
            _res("s-fail", VerdictStatus.FAIL),
            _res("s-inc", VerdictStatus.INCONCLUSIVE),
            _res("s-unsup", VerdictStatus.UNSUPPORTED),
        ],
        tmp_path / "junit.xml",
    )
    root = ET.fromstring(out.read_text(encoding="utf-8"))
    suite = root.find("testsuite")
    assert suite is not None
    assert suite.attrib["tests"] == "4"
    assert suite.attrib["failures"] == "1"
    assert suite.attrib["errors"] == "1"
    assert suite.attrib["skipped"] == "1"
    assert root.find(".//failure") is not None
    assert root.find(".//error") is not None
    assert root.find(".//skipped") is not None
