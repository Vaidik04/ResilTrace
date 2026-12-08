"""Unit tests for safe AST evaluator, VerificationEngine, and 4-state verdict aggregation."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

from resiltrace.adapters.backend import BackendFixtureAdapter
from resiltrace.adapters.instrumentation import InstrumentationAdapter
from resiltrace.assertions.engine import VerificationEngine, aggregate_verdict
from resiltrace.assertions.evaluator import ExpressionError, evaluate_expression
from resiltrace.core.context import CleanupStack, ExecutionContext
from resiltrace.core.events import TimelineRecorder
from resiltrace.core.models import (
    AppConfig,
    BackendFixtureConfig,
    DeviceCapabilities,
    EvidenceLevel,
    ScenarioDefinition,
    ScenarioSpec,
    ScenarioStep,
    VerdictStatus,
)
from resiltrace.core.scheduler import SeededScheduler


def _ctx(tmp_path: Path) -> ExecutionContext:
    spec = ScenarioSpec(
        app=AppConfig(package="com.resiltrace.offlinenotes"),
        scenario=ScenarioDefinition(
            id="verify-test",
            steps=[ScenarioStep(id="s1", action="app.launch")],
        ),
    )
    t = TimelineRecorder()
    return ExecutionContext(
        run_id="r1",
        spec=spec,
        scenario_dir=tmp_path,
        artifacts_dir=tmp_path,
        capabilities=DeviceCapabilities(serial="emulator-5554", api_level=34, is_emulator=True),
        timeline=t,
        scheduler=SeededScheduler(1042),
        cleanup=CleanupStack(t),
    )


def test_ast_evaluator_supports_nested_calls_and_blocks_dunder() -> None:
    scope = {
        "outbox": {"pendingCount": 1},
        "notes": {"countByClientId": lambda cid: 1 if cid == "note-1042" else 0},
        "app": {"crashed": False},
    }
    res1 = evaluate_expression("outbox.pendingCount == 1", scope)
    assert res1.passed is True and res1.actual == 1 and res1.expected == 1

    res2 = evaluate_expression('notes.countByClientId("note-1042") == 1', scope)
    assert res2.passed is True

    res3 = evaluate_expression("app.crashed == false", scope)
    assert res3.passed is True

    with pytest.raises(ExpressionError, match="forbidden"):
        evaluate_expression("app.__class__", scope)


def test_verification_engine_end_to_end_layers(tmp_path: Path) -> None:
    adb = MagicMock()
    adb.is_package_debuggable.return_value = True
    adb.pidof.return_value = 9912
    adb.shell.return_value = "1"
    adb.run.return_value.returncode = 0
    adb.run.return_value.stdout = (
        'Result: Bundle[{result={"outbox": {"pendingCount": 0}, "notes": {"totalCount": 1}}}]'
    )

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"client_id": "note-1042", "count": 2})

    backend = BackendFixtureAdapter(BackendFixtureConfig(), transport=httpx.MockTransport(handler))
    probe = InstrumentationAdapter(adb, "com.resiltrace.offlinenotes")
    engine = VerificationEngine(adb, instrumentation=probe, backend=backend)
    ctx = _ctx(tmp_path)

    r_probe = engine.evaluate(
        ScenarioStep(
            id="check_outbox",
            action="assert",
            adapter="instrumentation",
            check="outbox.pendingCount == 0",
        ),
        ctx,
    )
    assert r_probe.status == VerdictStatus.PASS
    assert r_probe.evidence_level == EvidenceLevel.VERIFIED

    # Duplicate record on backend -> FAIL!
    r_backend = engine.evaluate(
        ScenarioStep(
            id="check_dup",
            action="assert",
            adapter="backend_fixture",
            check='notes.countByClientId("note-1042") == 1',
        ),
        ctx,
    )
    assert r_backend.status == VerdictStatus.FAIL
    assert r_backend.actual == 2
    assert r_backend.expected == 1

    r_total = engine.evaluate(
        ScenarioStep(
            id="check_total",
            action="assert",
            adapter="backend_fixture",
            check="notes.totalCount == 2",
        ),
        ctx,
    )
    assert r_total.status == VerdictStatus.PASS

    verdict, diag = aggregate_verdict([r_probe, r_backend])
    assert verdict == VerdictStatus.FAIL
    assert "check_dup" in diag
    backend.close()


def test_verification_engine_marks_missing_probe_unsupported(tmp_path: Path) -> None:
    adb = MagicMock()
    engine = VerificationEngine(adb)
    ctx = _ctx(tmp_path)
    res = engine.evaluate(
        ScenarioStep(
            id="db_check",
            action="assert",
            adapter="instrumentation",
            check="outbox.pendingCount == 0",
        ),
        ctx,
    )
    assert res.status == VerdictStatus.UNSUPPORTED
    verdict, _ = aggregate_verdict([res])
    assert verdict == VerdictStatus.UNSUPPORTED
