"""Unit tests for logcat crash scanning, redaction, and evidence bundle layout."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

from resiltrace.core.context import CleanupStack, ExecutionContext
from resiltrace.core.events import TimelineRecorder
from resiltrace.core.models import (
    AppConfig,
    DeviceCapabilities,
    RedactionConfig,
    RunResult,
    ScenarioDefinition,
    ScenarioSpec,
    ScenarioStep,
    VerdictStatus,
)
from resiltrace.core.scheduler import SeededScheduler
from resiltrace.evidence.collector import EvidenceCollector
from resiltrace.evidence.logcat import scan_logcat_crashes
from resiltrace.evidence.redactor import ArtifactRedactor
from resiltrace.evidence.screenshots import capture_screenshot


def test_redactor_scrubs_tokens_and_nested_dicts() -> None:
    cfg = RedactionConfig()
    redactor = ArtifactRedactor(cfg.patterns)

    raw = "Authorization: Bearer abc.def.ghi token=supersecret123"
    scrubbed = redactor.redact_text(raw)
    assert "abc.def.ghi" not in scrubbed
    assert "supersecret123" not in scrubbed
    assert "[REDACTED]" in scrubbed

    nested = redactor.redact_value({"headers": ["Bearer my-secret-jwt"]})
    assert nested == {"headers": ["[REDACTED]"]}


def test_scan_logcat_crashes_matches_target_package() -> None:
    sample_log = """
12-05 12:00:01.000  1000  1000 E AndroidRuntime: FATAL EXCEPTION: main
12-05 12:00:01.000  1000  1000 E AndroidRuntime: Process: com.other.app, PID: 123
12-05 12:00:02.000  2000  2000 E AndroidRuntime: FATAL EXCEPTION: main
12-05 12:00:02.000  2000  2000 E AndroidRuntime: Process: com.resiltrace.offlinenotes, PID: 456
"""
    hits = scan_logcat_crashes(sample_log, "com.resiltrace.offlinenotes")
    assert len(hits) == 1
    assert "PID: 456" in hits[0]


def test_capture_screenshot_validates_png_header(tmp_path: Path) -> None:
    adb = MagicMock()
    adb.run_bytes.return_value = b"\x89PNG\r\n\x1a\nFAKEPNG"
    out = tmp_path / "shot.png"
    assert capture_screenshot(adb, "emulator-5554", out) is True
    assert out.exists()

    adb.run_bytes.return_value = b"not-a-png"
    assert capture_screenshot(adb, "emulator-5554", tmp_path / "bad.png") is False


def test_evidence_collector_writes_expected_structure(tmp_path: Path) -> None:
    adb = MagicMock()
    adb.shell.return_value = "versionName=1.0 versionCode=1 DEBUGGABLE"
    spec = ScenarioSpec(
        app=AppConfig(package="com.resiltrace.offlinenotes"),
        scenario=ScenarioDefinition(
            id="ev-test",
            steps=[ScenarioStep(id="s1", action="app.launch")],
        ),
    )
    caps = DeviceCapabilities(serial="emulator-5554", api_level=34, is_emulator=True)
    timeline = TimelineRecorder()
    ctx = ExecutionContext(
        run_id="run-001",
        spec=spec,
        scenario_dir=tmp_path,
        artifacts_dir=tmp_path / "run-001",
        capabilities=caps,
        timeline=timeline,
        scheduler=SeededScheduler(1042),
        cleanup=CleanupStack(timeline),
    )
    collector = EvidenceCollector(
        tmp_path, "run-001", ArtifactRedactor(spec.scenario.redaction.patterns)
    )
    collector.save_frozen_scenario(ctx)
    now = datetime.now(tz=UTC)
    result = RunResult(
        run_id="run-001",
        scenario_id="ev-test",
        seed=1042,
        status=VerdictStatus.PASS,
        diagnosis="All assertions passed.",
        device=caps,
        app_package="com.resiltrace.offlinenotes",
        started_at=now,
        finished_at=now,
        duration_seconds=1.2,
        artifacts_dir=str(collector.run_dir),
    )
    collector.finalize_logs_and_metadata(adb, ctx, result, "Auth Bearer topsecret123")

    assert (collector.run_dir / "scenario.yaml").exists()
    assert (collector.metadata_dir / "device.json").exists()
    assert (collector.metadata_dir / "application.json").exists()
    assert (collector.metadata_dir / "execution.json").exists()
    log_content = (collector.logs_dir / "logcat.txt").read_text(encoding="utf-8")
    assert "topsecret123" not in log_content
    assert "[REDACTED]" in log_content
