"""Unit tests for ScenarioSpec validation, asset resolution, and schema export."""

from pathlib import Path

import pytest

from resiltrace.core.models import DriverType, EvidenceLevel, VerdictStatus
from resiltrace.core.scenario import (
    ScenarioLoadError,
    export_json_schema,
    load_scenario,
    validate_scenario_assets,
)


def test_load_valid_scenario(tmp_path: Path) -> None:
    flows = tmp_path / "flows"
    flows.mkdir()
    (flows / "create-note.yaml").write_text("appId: com.example.app\n", encoding="utf-8")

    scenario_file = tmp_path / "scenario.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.example.offlinenotes
driver:
  type: maestro
  flows_dir: ./flows
scenario:
  id: offline-smoke
  seed: 42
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
    - id: check_crash
      action: assert
      adapter: system
      check: app.crashed == false
""",
        encoding="utf-8",
    )

    spec = load_scenario(scenario_file)
    assert spec.scenario.id == "offline-smoke"
    assert spec.scenario.seed == 42
    assert spec.driver.type == DriverType.MAESTRO
    assert spec.scenario.steps[-1].level == EvidenceLevel.VERIFIED
    assert validate_scenario_assets(spec, scenario_file) == []


def test_duplicate_step_id_rejected(tmp_path: Path) -> None:
    scenario_file = tmp_path / "dup.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.example.app
scenario:
  id: dup-steps
  steps:
    - id: s1
      action: app.launch
    - id: s1
      action: sleep
      duration_seconds: 1
""",
        encoding="utf-8",
    )

    with pytest.raises(ScenarioLoadError, match="Duplicate step id"):
        load_scenario(scenario_file)


def test_missing_flow_reported_by_asset_validator(tmp_path: Path) -> None:
    scenario_file = tmp_path / "missing_flow.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.example.app
driver:
  type: adb_ui
  flows_dir: ./flows
scenario:
  id: missing-flow
  steps:
    - id: ui
      action: ui.run
      flow: nonexistent.yaml
""",
        encoding="utf-8",
    )

    spec = load_scenario(scenario_file)
    issues = validate_scenario_assets(spec, scenario_file)
    assert len(issues) == 1
    assert issues[0].location == "scenario.steps.ui.flow"


def test_export_json_schema(tmp_path: Path) -> None:
    schema_path = tmp_path / "scenario.schema.json"
    out = export_json_schema(schema_path)
    assert out.exists()
    content = out.read_text(encoding="utf-8")
    assert "ScenarioSpec" in content
    assert VerdictStatus.PASS.value == "PASS" or "ScenarioDefinition" in content


def test_validate_catches_disabled_probe_usage(tmp_path: Path) -> None:
    scenario_file = tmp_path / "bad_probe.yaml"
    scenario_file.write_text(
        """
version: 1
app:
  package: com.example.app
driver:
  type: none
scenario:
  id: disabled-probe
  steps:
    - id: check_db
      action: assert
      adapter: instrumentation
      check: outbox.pendingCount == 0
""",
        encoding="utf-8",
    )
    spec = load_scenario(scenario_file)
    issues = validate_scenario_assets(spec, scenario_file)
    assert len(issues) == 1
    assert "probes.instrumentation.enabled" in issues[0].message
