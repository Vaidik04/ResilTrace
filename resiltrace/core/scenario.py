"""YAML scenario loading, path validation, and JSON Schema export."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from resiltrace.core.models import DriverType, ScenarioSpec


class ScenarioLoadError(Exception):
    """Raised when a scenario file cannot be read or fails schema validation."""


@dataclass
class ValidationIssue:
    """Actionable configuration issue reported by `resiltrace validate`."""

    location: str
    message: str


def load_scenario(path: Path) -> ScenarioSpec:
    """Parse and validate a scenario YAML file into a typed ScenarioSpec."""
    if not path.exists():
        raise ScenarioLoadError(f"Scenario file not found: {path}")

    try:
        raw_text = path.read_text(encoding="utf-8")
        data: Any = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        raise ScenarioLoadError(f"Failed to parse YAML '{path}': {exc}") from exc

    if not isinstance(data, dict):
        raise ScenarioLoadError(f"Scenario file '{path}' must define a YAML mapping at top level.")

    try:
        return ScenarioSpec.model_validate(data)
    except ValidationError as exc:
        formatted = "; ".join(
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}"
            for err in exc.errors()
        )
        raise ScenarioLoadError(f"Scenario validation failed in '{path}': {formatted}") from exc


def validate_scenario_assets(spec: ScenarioSpec, scenario_path: Path) -> list[ValidationIssue]:
    """Check referenced local assets (APK and UI flow files) relative to scenario or CWD."""
    issues: list[ValidationIssue] = []
    base_dir = scenario_path.parent

    if spec.app.apk:
        apk_path = resolve_asset_path(spec.app.apk, base_dir)
        if not apk_path.exists():
            issues.append(
                ValidationIssue(
                    location="app.apk",
                    message=f"APK file does not exist: {apk_path}",
                )
            )

    if spec.driver.type != DriverType.NONE:
        flows_dir = resolve_asset_path(spec.driver.flows_dir, base_dir)
        for step in spec.scenario.steps:
            if step.action == "ui.run" and step.flow:
                flow_path = resolve_flow_path(step.flow, flows_dir, base_dir)
                if not flow_path.exists():
                    issues.append(
                        ValidationIssue(
                            location=f"scenario.steps.{step.id}.flow",
                            message=f"UI flow file not found: {flow_path}",
                        )
                    )

    for step in spec.scenario.steps:
        if (
            step.action == "probe.configure"
            or step.adapter in ("instrumentation", "database", "application_state")
            or step.source in ("instrumentation", "database", "application_state")
        ) and not spec.probes.instrumentation.enabled:
            issues.append(
                ValidationIssue(
                    location=f"scenario.steps.{step.id}",
                    message=(
                        "Step requires instrumentation probe, "
                        "but probes.instrumentation.enabled is false."
                    ),
                )
            )
        if (
            step.action == "backend.fault"
            or step.adapter in ("backend", "backend_fixture")
            or step.source in ("backend", "backend_fixture")
        ) and spec.probes.backend_fixture is None:
            issues.append(
                ValidationIssue(
                    location=f"scenario.steps.{step.id}",
                    message=(
                        "Step requires backend fixture, "
                        "but probes.backend_fixture is not configured."
                    ),
                )
            )

    return issues


def resolve_asset_path(raw_path: str, scenario_dir: Path) -> Path:
    """Resolve an asset path preferring CWD first, then relative to scenario directory."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    if candidate.exists():
        return candidate.resolve()
    rel_to_scenario = (scenario_dir / candidate).resolve()
    if rel_to_scenario.exists():
        return rel_to_scenario
    return candidate.resolve()


def resolve_flow_path(flow_ref: str, flows_dir: Path, scenario_dir: Path) -> Path:
    """Resolve a UI flow file under flows_dir or relative to scenario_dir."""
    flow_path = Path(flow_ref)
    if flow_path.is_absolute():
        return flow_path
    under_flows = (flows_dir / flow_path).resolve()
    if under_flows.exists():
        return under_flows
    rel_to_scenario = (scenario_dir / flow_path).resolve()
    if rel_to_scenario.exists():
        return rel_to_scenario
    return under_flows


def export_json_schema(output_path: Path) -> Path:
    """Write JSON Schema (draft 2020-12 compatible) derived from ScenarioSpec."""
    schema = ScenarioSpec.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    return output_path
