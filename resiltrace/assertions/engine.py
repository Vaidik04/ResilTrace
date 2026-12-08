"""Verification engine correlating system, UI, instrumentation, and backend checks."""

from __future__ import annotations

from typing import Any

from resiltrace.adapters.adb_ui import parse_ui_hierarchy
from resiltrace.adapters.backend import BackendAdapterError, BackendFixtureAdapter
from resiltrace.adapters.instrumentation import InstrumentationAdapter, ProbeError
from resiltrace.assertions.evaluator import ExpressionError, evaluate_expression
from resiltrace.core.context import ExecutionContext
from resiltrace.core.models import (
    AssertionResult,
    EvidenceLevel,
    ScenarioStep,
    VerdictStatus,
)
from resiltrace.devices.adb import AdbClient
from resiltrace.evidence.logcat import scan_logcat_crashes


class VerificationEngine:
    """Dispatches assertion & wait_for checks to their configured evidence adapter."""

    def __init__(
        self,
        adb: AdbClient,
        *,
        instrumentation: InstrumentationAdapter | None = None,
        backend: BackendFixtureAdapter | None = None,
    ) -> None:
        self.adb = adb
        self.instrumentation = instrumentation
        self.backend = backend

    def evaluate(
        self,
        step: ScenarioStep,
        ctx: ExecutionContext,
        *,
        logcat_text: str = "",
    ) -> AssertionResult:
        adapter_name = step.adapter or step.source or ""
        expr = step.check or step.condition or ""
        level = step.level

        try:
            if adapter_name == "system":
                scope = self._build_system_scope(ctx, logcat_text)
            elif adapter_name == "ui":
                level = EvidenceLevel.OBSERVED
                scope = self._build_ui_scope(ctx)
            elif adapter_name in ("instrumentation", "database", "application_state"):
                if self.instrumentation is None:
                    return AssertionResult(
                        step_id=step.id,
                        adapter=adapter_name,
                        expression=expr,
                        status=VerdictStatus.UNSUPPORTED,
                        evidence_level=level,
                        required=step.required,
                        message="Instrumentation probe is not enabled in scenario.probes.",
                    )
                scope = self.instrumentation.inspect_snapshot(ctx.capabilities.serial)
            elif adapter_name in ("backend", "backend_fixture"):
                if self.backend is None:
                    return AssertionResult(
                        step_id=step.id,
                        adapter=adapter_name,
                        expression=expr,
                        status=VerdictStatus.UNSUPPORTED,
                        evidence_level=level,
                        required=step.required,
                        message="Backend fixture is not configured in scenario.probes.",
                    )
                scope = self._build_backend_scope()
            else:
                return AssertionResult(
                    step_id=step.id,
                    adapter=adapter_name,
                    expression=expr,
                    status=VerdictStatus.UNSUPPORTED,
                    evidence_level=level,
                    required=step.required,
                    message=f"Unknown assertion adapter '{adapter_name}'.",
                )

            outcome = evaluate_expression(expr, scope)
        except (ProbeError, BackendAdapterError) as exc:
            return AssertionResult(
                step_id=step.id,
                adapter=adapter_name,
                expression=expr,
                status=VerdictStatus.INCONCLUSIVE,
                evidence_level=level,
                required=step.required,
                message=str(exc),
            )
        except ExpressionError as exc:
            return AssertionResult(
                step_id=step.id,
                adapter=adapter_name,
                expression=expr,
                status=VerdictStatus.INCONCLUSIVE,
                evidence_level=level,
                required=step.required,
                message=f"Assertion evaluation error: {exc}",
            )

        status = VerdictStatus.PASS if outcome.passed else VerdictStatus.FAIL
        msg = (
            "Assertion passed"
            if outcome.passed
            else f"Expected {outcome.expected!r}, got {outcome.actual!r}"
        )
        return AssertionResult(
            step_id=step.id,
            adapter=adapter_name,
            expression=expr,
            status=status,
            evidence_level=level,
            required=step.required,
            expected=outcome.expected,
            actual=outcome.actual,
            message=msg,
        )

    def _build_system_scope(self, ctx: ExecutionContext, logcat_text: str) -> dict[str, Any]:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package
        pid = self.adb.pidof(serial, package)
        crashes = scan_logcat_crashes(logcat_text, package) if logcat_text else []
        wifi_on = self.adb.shell(serial, "settings get global wifi_on", check=False).strip() != "0"
        mobile_on = (
            self.adb.shell(serial, "settings get global mobile_data", check=False).strip() != "0"
        )
        return {
            "app": {
                "crashed": len(crashes) > 0,
                "crashCount": len(crashes),
                "running": pid is not None,
                "pid": pid,
                "pidChanged": (
                    ctx.initial_pid is not None and pid is not None and pid != ctx.initial_pid
                ),
            },
            "network": {
                "wifiOn": wifi_on,
                "mobileDataOn": mobile_on,
            },
        }

    def _build_ui_scope(self, ctx: ExecutionContext) -> dict[str, Any]:
        serial = ctx.capabilities.serial
        self.adb.shell(serial, "uiautomator dump /sdcard/resiltrace_assert.xml", check=False)
        xml_text = self.adb.shell(serial, "cat /sdcard/resiltrace_assert.xml", check=False)
        nodes = parse_ui_hierarchy(xml_text) if xml_text.lstrip().startswith("<") else []
        texts = [n.text for n in nodes if n.text] + [
            n.content_desc for n in nodes if n.content_desc
        ]
        return {
            "screen": {
                "texts": texts,
                "containsText": lambda q: any(str(q) in t for t in texts),
            }
        }

    def _build_backend_scope(self) -> dict[str, Any]:
        backend = self.backend
        if backend is None:
            raise RuntimeError("Backend adapter missing")
        return {"notes": _BackendNotesProxy(backend)}


class _BackendNotesProxy:
    """Lazy DSL proxy exposing backend fixture summary and client-filtered counts."""

    def __init__(self, backend: BackendFixtureAdapter) -> None:
        self._backend = backend

    @property
    def totalCount(self) -> int:  # noqa: N802 — matches scenario DSL camelCase
        payload = self._backend.verify_summary()
        return int(payload.get("total_count", payload.get("count", 0)))

    def countByClientId(self, client_id: str) -> int:  # noqa: N802
        payload = self._backend.verify_client_record(client_id)
        return int(payload.get("count", 0))


def aggregate_verdict(
    assertions: list[AssertionResult],
    *,
    unsupported_reasons: list[str] | None = None,
    fatal_crashes: list[str] | None = None,
) -> tuple[VerdictStatus, str]:
    """Combine assertion outcomes and fatal observations into one of 4 statuses."""
    if unsupported_reasons:
        return VerdictStatus.UNSUPPORTED, unsupported_reasons[0]

    required_unsupported = [
        a for a in assertions if a.required and a.status == VerdictStatus.UNSUPPORTED
    ]
    if required_unsupported:
        first = required_unsupported[0]
        return (
            VerdictStatus.UNSUPPORTED,
            f"Required assertion '{first.step_id}' unsupported: {first.message}",
        )

    failed = [a for a in assertions if a.required and a.status == VerdictStatus.FAIL]
    if failed:
        first = failed[0]
        return (
            VerdictStatus.FAIL,
            f"Invariant violated at '{first.step_id}' ({first.expression}): {first.message}",
        )

    if fatal_crashes:
        return (
            VerdictStatus.FAIL,
            f"Unhandled crash detected in logcat: {fatal_crashes[0].splitlines()[0]}",
        )

    inconclusive = [a for a in assertions if a.required and a.status == VerdictStatus.INCONCLUSIVE]
    if inconclusive:
        first = inconclusive[0]
        return (
            VerdictStatus.INCONCLUSIVE,
            f"Could not verify '{first.step_id}': {first.message}",
        )

    return VerdictStatus.PASS, f"All {len(assertions)} assertions passed with verified cleanup."
