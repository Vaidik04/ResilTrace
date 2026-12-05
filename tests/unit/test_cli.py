"""CLI command integration tests via Typer CliRunner."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from resiltrace.cli.main import app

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
