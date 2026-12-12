"""Pydantic models for ResilTrace scenarios, device capabilities, and run results."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator


class VerdictStatus(StrEnum):
    """Four-state reliability classification (never collapses unknown into PASS)."""

    PASS = "PASS"
    FAIL = "FAIL"
    INCONCLUSIVE = "INCONCLUSIVE"
    UNSUPPORTED = "UNSUPPORTED"


class EvidenceLevel(StrEnum):
    """Distinguishes surface UI observations from authoritative probe/system checks."""

    OBSERVED = "OBSERVED"
    VERIFIED = "VERIFIED"


class InstallMode(StrEnum):
    """Controls APK installation behavior prior to scenario execution."""

    ALWAYS = "always"
    IF_MISSING = "if_missing"
    NEVER = "never"


class DriverType(StrEnum):
    """Supported UI automation driver backends."""

    MAESTRO = "maestro"
    ADB_UI = "adb_ui"
    NONE = "none"


class AppConfig(BaseModel):
    """Target Android application under test."""

    package: str = Field(..., min_length=3, description="Android applicationId / package name.")
    apk: str | None = Field(default=None, description="Optional path to debug/test APK.")
    activity: str | None = Field(
        default=None,
        description="Optional launcher activity component; resolved via monkey if omitted.",
    )
    install_mode: InstallMode = InstallMode.IF_MISSING
    clear_data_before_run: bool = True


class DriverConfig(BaseModel):
    """UI automation driver selection."""

    type: DriverType = DriverType.MAESTRO
    flows_dir: str = "./flows"


class InstrumentationProbeConfig(BaseModel):
    """Settings for the debug-only Kotlin ResilTraceProbe ContentProvider."""

    enabled: bool = False
    authority: str | None = Field(
        default=None,
        description="ContentProvider authority, defaults to '<package>.resiltrace.probe'.",
    )


class BackendFixtureConfig(BaseModel):
    """Local or test backend verification endpoint."""

    base_url: str = "http://127.0.0.1:8787"
    verify_endpoint: str = "/_resiltrace/verify"
    reset_endpoint: str = "/_resiltrace/reset"
    faults_endpoint: str = "/_resiltrace/faults"
    reset_before_run: bool = True


class ProbesConfig(BaseModel):
    """Optional instrumentation and backend fixture adapters (omitted in black-box mode)."""

    instrumentation: InstrumentationProbeConfig = Field(
        default_factory=InstrumentationProbeConfig
    )
    backend_fixture: BackendFixtureConfig | None = None


class RedactionConfig(BaseModel):
    """Artifact redaction controls applied before persisting logs and reports."""

    patterns: list[str] = Field(
        default_factory=lambda: [
            r"Bearer\s+[A-Za-z0-9\-\._~\+\/]+=*",
            r"eyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+",
            r"(?i)(api[_-]?key|password|secret|token)\s*[:=]\s*['\"]?[^\s'\";]+",
        ]
    )
    disable_screenshots: bool = False


StepAction = Literal[
    "app.launch",
    "app.restart",
    "fault.inject",
    "fault.restore",
    "probe.configure",
    "backend.fault",
    "ui.run",
    "wait_for",
    "assert",
    "evidence.capture",
    "sleep",
]


class ScenarioStep(BaseModel):
    """Single step in a ResilTrace reliability scenario."""

    id: str = Field(..., min_length=1)
    action: StepAction
    module: str | None = None
    profile: str | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    flow: str | None = None
    mode: str | None = None
    adapter: str | None = None
    source: str | None = None
    check: str | None = None
    condition: str | None = None
    level: EvidenceLevel = EvidenceLevel.VERIFIED
    required: bool = True
    timeout_seconds: float = Field(default=30.0, gt=0)
    poll_interval_ms: int = Field(default=500, ge=100)
    duration_seconds: float | None = Field(default=None, gt=0)
    label: str | None = None
    screenshot: bool = True

    @field_validator("level", mode="before")
    @classmethod
    def _normalize_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @model_validator(mode="after")
    def validate_action_fields(self) -> ScenarioStep:
        if self.action == "fault.inject" and not self.module:
            raise ValueError("fault.inject steps require 'module'")
        if self.action == "fault.restore" and not self.module:
            raise ValueError("fault.restore steps require 'module'")
        if self.action == "ui.run" and not self.flow:
            raise ValueError("ui.run steps require 'flow'")
        if self.action == "assert" and (not self.adapter or not self.check):
            raise ValueError("assert steps require both 'adapter' and 'check'")
        if self.action == "wait_for" and (not self.source or not self.condition):
            raise ValueError("wait_for steps require both 'source' and 'condition'")
        if self.action == "sleep" and self.duration_seconds is None:
            raise ValueError("sleep steps require 'duration_seconds'")
        return self


class ScenarioDefinition(BaseModel):
    """Scenario metadata, determinism seed, and ordered steps."""

    id: str = Field(..., pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
    description: str = ""
    seed: int = 1042
    timeout_seconds: float = Field(default=180.0, gt=0)
    redaction: RedactionConfig = Field(default_factory=RedactionConfig)
    steps: list[ScenarioStep] = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_unique_step_ids(self) -> ScenarioDefinition:
        seen: set[str] = set()
        for step in self.steps:
            if step.id in seen:
                raise ValueError(f"Duplicate step id '{step.id}' in scenario '{self.id}'")
            seen.add(step.id)
        return self


class ScenarioSpec(BaseModel):
    """Top-level parsed ResilTrace scenario YAML specification."""

    version: Literal[1] = 1
    app: AppConfig
    driver: DriverConfig = Field(default_factory=DriverConfig)
    probes: ProbesConfig = Field(default_factory=ProbesConfig)
    scenario: ScenarioDefinition


class DeviceCapabilities(BaseModel):
    """Discovered runtime capabilities for an attached Android device or emulator."""

    serial: str
    model: str = "unknown"
    api_level: int = 0
    android_version: str = "unknown"
    is_emulator: bool = False
    is_rooted: bool = False
    emulator_console_available: bool = False
    connectivity_toggle_supported: bool = True
    airplane_mode_supported: bool = False
    doze_supported: bool = True
    runtime_permissions_supported: bool = True
    notes: list[str] = Field(default_factory=list)


class TimelineEvent(BaseModel):
    """Chronological event emitted during a scenario execution."""

    offset_ms: int
    timestamp: datetime
    category: Literal["lifecycle", "fault", "ui", "assertion", "evidence", "cleanup", "system"]
    step_id: str | None = None
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class AssertionResult(BaseModel):
    """Evaluated outcome for a single assertion or wait condition."""

    step_id: str
    adapter: str
    expression: str
    status: VerdictStatus
    evidence_level: EvidenceLevel
    required: bool = True
    expected: Any = None
    actual: Any = None
    message: str = ""


class RunResult(BaseModel):
    """Machine-readable summary of a completed ResilTrace execution."""

    run_id: str
    scenario_id: str
    scenario_version: int = 1
    seed: int
    status: VerdictStatus
    diagnosis: str
    device: DeviceCapabilities
    app_package: str
    started_at: datetime
    finished_at: datetime
    duration_seconds: float
    assertions: list[AssertionResult] = Field(default_factory=list)
    timeline: list[TimelineEvent] = Field(default_factory=list)
    screenshots: list[str] = Field(default_factory=list)
    cleanup_verified: bool = True
    cleanup_errors: list[str] = Field(default_factory=list)
    artifacts_dir: str
