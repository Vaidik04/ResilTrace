"""Run bundle organizer writing local-first metadata, logs, and frozen scenario."""

from __future__ import annotations

import json
import platform
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from resiltrace import __version__
from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import RunResult
from resiltrace.devices.adb import AdbClient
from resiltrace.evidence.redactor import ArtifactRedactor
from resiltrace.evidence.screenshots import capture_screenshot


def create_run_id(scenario_id: str) -> str:
    """Generate a sortable unique run ID like `20261205-123000_offline_a1b2c3`."""
    stamp = datetime.now(tz=UTC).strftime("%Y%m%d-%H%M%S")
    suffix = uuid.uuid4().hex[:6]
    return f"{stamp}_{scenario_id}_{suffix}"


class EvidenceCollector:
    """Manages `resiltrace-results/<run-id>/` files and artifact redaction."""

    def __init__(self, output_root: Path, run_id: str, redactor: ArtifactRedactor) -> None:
        self.run_dir = (output_root / run_id).resolve()
        self.logs_dir = self.run_dir / "logs"
        self.screenshots_dir = self.run_dir / "screenshots"
        self.metadata_dir = self.run_dir / "metadata"
        self.redactor = redactor

        for directory in (
            self.run_dir,
            self.logs_dir,
            self.screenshots_dir,
            self.metadata_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    def save_frozen_scenario(self, ctx: ExecutionContext) -> Path:
        out_path = self.run_dir / "scenario.yaml"
        payload = ctx.spec.model_dump(mode="json")
        out_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        return out_path

    def capture_step_screenshot(
        self, adb: AdbClient, ctx: ExecutionContext, label: str
    ) -> Path | None:
        if ctx.spec.scenario.redaction.disable_screenshots:
            ctx.timeline.emit("evidence", f"Screenshot '{label}' skipped by redaction policy")
            return None

        index = len(ctx.screenshots) + 1
        safe_label = "".join(c if c.isalnum() or c in "-_" else "_" for c in label)
        filename = f"{index:02d}_{safe_label}.png"
        target = self.screenshots_dir / filename
        if capture_screenshot(adb, ctx.capabilities.serial, target):
            rel_path = f"screenshots/{filename}"
            ctx.screenshots.append(rel_path)
            ctx.timeline.emit("evidence", f"Captured screenshot {rel_path}")
            return target
        ctx.timeline.emit("evidence", f"Failed to capture screenshot '{label}'")
        return None

    def finalize_logs_and_metadata(
        self,
        adb: AdbClient,
        ctx: ExecutionContext,
        result: RunResult,
        raw_logcat: str,
    ) -> None:
        redacted_log = self.redactor.redact_text(raw_logcat)
        (self.logs_dir / "logcat.txt").write_text(redacted_log, encoding="utf-8")

        self._write_json(
            self.logs_dir / "device-events.json",
            self.redactor.redact_value(ctx.device_events),
        )
        self._write_json(
            self.logs_dir / "network-events.json",
            self.redactor.redact_value(ctx.network_events),
        )
        self._write_json(
            self.metadata_dir / "device.json",
            ctx.capabilities.model_dump(mode="json"),
        )
        app_dump = adb.shell(
            ctx.capabilities.serial, f"dumpsys package {ctx.spec.app.package}", check=False
        )
        version_name = self._extract_pkg_field(app_dump, "versionName=")
        version_code = self._extract_pkg_field(app_dump, "versionCode=")
        self._write_json(
            self.metadata_dir / "application.json",
            {
                "package": ctx.spec.app.package,
                "versionName": version_name,
                "versionCode": version_code,
                "debuggable": "DEBUGGABLE" in app_dump,
            },
        )
        self._write_json(
            self.metadata_dir / "execution.json",
            {
                "run_id": result.run_id,
                "resiltrace_version": __version__,
                "seed": result.seed,
                "status": result.status.value,
                "host_os": platform.platform(),
                "python_version": platform.python_version(),
                "started_at": result.started_at.isoformat(),
                "finished_at": result.finished_at.isoformat(),
                "duration_seconds": result.duration_seconds,
            },
        )

    @staticmethod
    def _extract_pkg_field(dumpsys_out: str, prefix: str) -> str:
        for token in dumpsys_out.split():
            if token.startswith(prefix):
                return token.split("=", 1)[1]
        return "unknown"

    @staticmethod
    def _write_json(path: Path, payload: Any) -> None:
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
