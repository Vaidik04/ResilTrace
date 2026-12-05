"""Validate all shipped scenarios under scenarios/ parse cleanly."""

from pathlib import Path

import pytest

from resiltrace.core.scenario import load_scenario

REPO_ROOT = Path(__file__).resolve().parents[2]
SCENARIO_FILES = sorted((REPO_ROOT / "scenarios").rglob("*.yaml"))


@pytest.mark.parametrize("scenario_path", SCENARIO_FILES, ids=lambda p: p.name)
def test_shipped_scenario_is_schema_valid(scenario_path: Path) -> None:
    spec = load_scenario(scenario_path)
    assert spec.version == 1
    assert len(spec.scenario.steps) >= 3
