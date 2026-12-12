"""CLI command integration tests via Typer CliRunner."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from typer.testing import CliRunner

from resiltrace.cli.main import app
from resiltrace.core.models import DeviceCapabilities, RunResult, VerdictStatus
from resiltrace.reporting.json_report import write_json_report

runner = CliRunner()


def test_cli_version_and_init_and_validate(tmp_path: Path) -> None:
    res_ver = runner.invoke(app, ["--version"])
    assert res_ver.exit_code == 0
    assert "resiltrace" in res_ver.stdout

    res_init = runner.invoke(app, ["init", str(tmp_path)])
    assert res_init.exit_code == 0
    starter = tmp_path / "scenarios" / "smoke-offline.yaml"
    assert starter.exists()

    res_val = runner.invoke(app, ["validate", str(starter)])
    assert res_val.exit_code == 0
    assert "Valid scenario: smoke-offline" in res_val.stdout


def test_cli_validate_missing_file_returns_exit_2(tmp_path: Path) -> None:
    res = runner.invoke(app, ["validate", str(tmp_path / "nope.yaml")])
    assert res.exit_code == 2


def test_cli_doctor_runs() -> None:
    res = runner.invoke(app, ["doctor"])
    assert res.exit_code in (0, 1)
    assert "ResilTrace Environment Doctor" in res.stdout


def test_cli_runs_lists_saved_results(tmp_path: Path) -> None:
    run_dir = tmp_path / "20261206-120000_smoke_abc123"
    now = datetime.now(tz=UTC)
    result = RunResult(
        run_id="20261206-120000_smoke_abc123",
        scenario_id="smoke-offline",
        seed=42,
        status=VerdictStatus.PASS,
        diagnosis="All passed",
        device=DeviceCapabilities(serial="emulator-5554", api_level=36, is_emulator=True),
        app_package="com.resiltrace.offlinenotes",
        started_at=now,
        finished_at=now,
        duration_seconds=2.5,
        artifacts_dir=str(run_dir),
    )
    write_json_report(result, run_dir / "result.json")

    res = runner.invoke(app, ["runs", "--output", str(tmp_path)])
    assert res.exit_code == 0
    assert "smoke-offline" in res.stdout
    assert "PASS" in res.stdout


def test_cli_run_empty_directory_returns_exit_2(tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_scenarios"
    empty_dir.mkdir()
    res = runner.invoke(app, ["run", str(empty_dir)])
    assert res.exit_code == 2
    assert "No scenario YAML files found" in res.stdout


def test_cli_validate_directory_validates_all_scenarios(tmp_path: Path) -> None:
    runner.invoke(app, ["init", str(tmp_path)])
    res = runner.invoke(app, ["validate", str(tmp_path / "scenarios")])
    assert res.exit_code == 0
    assert "Valid scenario: smoke-offline" in res.stdout
