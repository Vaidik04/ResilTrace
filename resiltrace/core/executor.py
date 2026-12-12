"""End-to-end scenario execution orchestrator with guaranteed cleanup."""

from __future__ import annotations

import contextlib
import signal
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from resiltrace.adapters.adb_ui import AdbUiAdapter
from resiltrace.adapters.backend import BackendAdapterError, BackendFixtureAdapter
from resiltrace.adapters.instrumentation import InstrumentationAdapter
from resiltrace.adapters.maestro import MaestroAdapter
from resiltrace.adapters.ui_base import UIAutomationAdapter
from resiltrace.assertions.engine import VerificationEngine, aggregate_verdict
from resiltrace.core.context import CleanupStack, ExecutionContext, RestoreFn, VerifyFn
from resiltrace.core.events import TimelineRecorder
from resiltrace.core.models import (
    AssertionResult,
    DeviceCapabilities,
    DriverType,
    EvidenceLevel,
    RunResult,
    ScenarioSpec,
    ScenarioStep,
    VerdictStatus,
)
from resiltrace.core.scenario import resolve_asset_path, resolve_flow_path
from resiltrace.core.scheduler import SeededScheduler
from resiltrace.devices.adb import AdbClient
from resiltrace.devices.manager import DeviceManager
from resiltrace.evidence.collector import EvidenceCollector, create_run_id
from resiltrace.evidence.logcat import LogcatCapture, scan_logcat_crashes
from resiltrace.evidence.redactor import ArtifactRedactor
from resiltrace.faults.base import FaultController, FaultHandle
from resiltrace.faults.registry import build_fault_registry
from resiltrace.reporting.html_report import write_html_report
from resiltrace.reporting.json_report import write_json_report


def _build_cleanup_hooks(
    ctrl: FaultController, ctx: ExecutionContext, handle: FaultHandle
) -> tuple[RestoreFn, VerifyFn]:
    """Bind typed restore/verify closures for CleanupStack."""

    def _restore() -> None:
        ctrl.restore(ctx, handle)

    def _verify() -> bool:
        return ctrl.verify_restored(ctx, handle)

    return _restore, _verify


class ScenarioExecutor:
    """Coordinates device setup, fault injection, UI flows, verification, and reporting."""

    def __init__(
        self,
        *,
        adb: AdbClient | None = None,
        device_manager: DeviceManager | None = None,
        fault_registry: dict[str, FaultController] | None = None,
        ui_adapter: UIAutomationAdapter | None = None,
        backend_adapter: BackendFixtureAdapter | None = None,
        instrumentation_adapter: InstrumentationAdapter | None = None,
    ) -> None:
        self.adb = adb or AdbClient()
        self.device_manager = device_manager or DeviceManager(self.adb)
        self.fault_registry = fault_registry or build_fault_registry(self.adb)
        self._custom_ui_adapter = ui_adapter
        self._custom_backend = backend_adapter
        self._custom_instrumentation = instrumentation_adapter

    def execute(
        self,
        spec: ScenarioSpec,
        scenario_path: Path,
        *,
        device_serial: str | None = None,
        seed_override: int | None = None,
        output_root: Path = Path("resiltrace-results"),
        skip_cleanup: bool = False,
        capabilities: DeviceCapabilities | None = None,
    ) -> RunResult:
        """Run a validated ScenarioSpec and return the persisted RunResult."""
        if seed_override is not None:
            spec = spec.model_copy(
                update={"scenario": spec.scenario.model_copy(update={"seed": seed_override})}
            )

        caps = capabilities or self.device_manager.resolve_device(device_serial)
        run_id = create_run_id(spec.scenario.id)
        redactor = ArtifactRedactor(spec.scenario.redaction.patterns)
        collector = EvidenceCollector(output_root, run_id, redactor)
        timeline = TimelineRecorder()
        cleanup = CleanupStack(timeline)

        ctx = ExecutionContext(
            run_id=run_id,
            spec=spec,
            scenario_dir=scenario_path.parent.resolve(),
            artifacts_dir=collector.run_dir,
            capabilities=caps,
            timeline=timeline,
            scheduler=SeededScheduler(spec.scenario.seed),
            cleanup=cleanup,
        )
        collector.save_frozen_scenario(ctx)

        started_at = datetime.now(tz=UTC)
        assertions: list[AssertionResult] = []
        unsupported_reasons = self._preflight_fault_support(spec, caps)

        ui_adapter = self._resolve_ui_adapter(spec)
        if spec.driver.type != DriverType.NONE and not unsupported_reasons:
            avail, reason = ui_adapter.check_available()
            if not avail:
                unsupported_reasons.append(reason)

        backend = self._custom_backend
        if backend is None and spec.probes.backend_fixture is not None:
            backend = BackendFixtureAdapter(spec.probes.backend_fixture)

        probe = self._custom_instrumentation
        if probe is None and spec.probes.instrumentation.enabled:
            probe = InstrumentationAdapter(
                self.adb,
                spec.app.package,
                authority=spec.probes.instrumentation.authority,
            )

        engine = VerificationEngine(self.adb, instrumentation=probe, backend=backend)
        logcat = LogcatCapture(self.adb, caps.serial)

        if unsupported_reasons:
            timeline.emit("system", f"Pre-flight UNSUPPORTED: {unsupported_reasons[0]}")
            return self._finalize_run(
                ctx=ctx,
                collector=collector,
                started_at=started_at,
                assertions=assertions,
                unsupported_reasons=unsupported_reasons,
                fatal_crashes=[],
                raw_logcat="",
                cleanup_verified=True,
                cleanup_errors=[],
            )

        prev_sigint = self._install_interrupt_guard(cleanup)
        raw_logcat = ""
        fatal_crashes: list[str] = []
        cleanup_verified = True
        cleanup_errors: list[str] = []

        try:
            resolved_apk = (
                resolve_asset_path(spec.app.apk, ctx.scenario_dir) if spec.app.apk else None
            )
            self.device_manager.prepare_app(caps.serial, spec.app, resolved_apk)
            if backend is not None and spec.probes.backend_fixture and (
                spec.probes.backend_fixture.reset_before_run
            ):
                try:
                    backend.reset()
                    timeline.emit("system", "Reset backend test fixture state")
                except BackendAdapterError as exc:
                    timeline.emit("system", f"Backend reset failed: {exc}")
                    assertions.append(
                        AssertionResult(
                            step_id="backend_reset",
                            adapter="backend_fixture",
                            expression="reset",
                            status=VerdictStatus.INCONCLUSIVE,
                            evidence_level=EvidenceLevel.VERIFIED,
                            message=str(exc),
                        )
                    )

            logcat.start()
            timeline.emit("lifecycle", f"Started scenario '{spec.scenario.id}' on {caps.serial}")

            for step in spec.scenario.steps:
                if timeline.elapsed_seconds > spec.scenario.timeout_seconds:
                    assertions.append(
                        AssertionResult(
                            step_id=step.id,
                            adapter="system",
                            expression="scenario.timeout",
                            status=VerdictStatus.FAIL,
                            evidence_level=EvidenceLevel.VERIFIED,
                            message=(
                                f"Scenario exceeded timeout of {spec.scenario.timeout_seconds}s"
                            ),
                        )
                    )
                    break

                self._run_step(
                    step=step,
                    ctx=ctx,
                    collector=collector,
                    ui_adapter=ui_adapter,
                    engine=engine,
                    logcat=logcat,
                    assertions=assertions,
                )

        finally:
            self._restore_interrupt_guard(prev_sigint)
            raw_logcat = logcat.collect()
            fatal_crashes = scan_logcat_crashes(raw_logcat, spec.app.package)

            if not skip_cleanup:
                summary = cleanup.run_all()
                cleanup_verified = summary.verified
                cleanup_errors = summary.errors
            if backend is not None and self._custom_backend is None:
                backend.close()

        return self._finalize_run(
            ctx=ctx,
            collector=collector,
            started_at=started_at,
            assertions=assertions,
            unsupported_reasons=[],
            fatal_crashes=fatal_crashes,
            raw_logcat=raw_logcat,
            cleanup_verified=cleanup_verified,
            cleanup_errors=cleanup_errors,
        )

    def _run_step(
        self,
        *,
        step: ScenarioStep,
        ctx: ExecutionContext,
        collector: EvidenceCollector,
        ui_adapter: UIAutomationAdapter,
        engine: VerificationEngine,
        logcat: LogcatCapture,
        assertions: list[AssertionResult],
    ) -> None:
        serial = ctx.capabilities.serial
        package = ctx.spec.app.package

        if step.action == "app.launch":
            self.adb.launch_app(serial, package, ctx.spec.app.activity)
            ctx.initial_pid = self.adb.pidof(serial, package)
            ctx.timeline.emit(
                "lifecycle",
                f"Launched {package} (pid={ctx.initial_pid})",
                step_id=step.id,
            )
            return

        if step.action == "app.restart":
            mode = step.mode or "force_stop_and_launch"
            if mode == "process_kill":
                self.adb.shell(serial, "input keyevent KEYCODE_HOME", check=False)
                time.sleep(0.5)
                self.adb.kill_background(serial, package)
            elif mode == "force_stop_and_launch":
                self.adb.force_stop(serial, package)
            time.sleep(0.5)
            self.adb.launch_app(serial, package, ctx.spec.app.activity)
            new_pid = self.adb.pidof(serial, package)
            ctx.timeline.emit(
                "lifecycle",
                f"Restarted {package} via {mode} (pid={new_pid})",
                step_id=step.id,
            )
            return

        if step.action == "fault.inject":
            assert step.module is not None
            ctrl = self.fault_registry[step.module]
            profile = step.profile or str(step.params.get("profile", "default"))
            baseline = ctrl.prepare(ctx, profile, step.params)
            handle = ctrl.apply(ctx, profile, step.params, baseline)
            label = f"{step.module}:{profile}:{step.id}"
            restore_fn, verify_fn = _build_cleanup_hooks(ctrl, ctx, handle)
            ctx.cleanup.push(label, restore_fn, verify_fn)
            ctx.timeline.emit(
                "fault",
                f"Injected {step.module}/{profile}",
                step_id=step.id,
                details=step.params,
            )
            return

        if step.action == "fault.restore":
            assert step.module is not None
            ctx.cleanup.pop_and_run_matching(f"{step.module}:")
            ctx.timeline.emit("fault", f"Restored {step.module}", step_id=step.id)
            return

        if step.action == "probe.configure":
            mode = step.mode or str(step.params.get("mode", "none"))
            if engine.instrumentation is None:
                assertions.append(
                    AssertionResult(
                        step_id=step.id,
                        adapter="instrumentation",
                        expression=f"probe.configure({mode})",
                        status=VerdictStatus.UNSUPPORTED,
                        evidence_level=EvidenceLevel.VERIFIED,
                        required=step.required,
                        message="Instrumentation probe is not enabled in scenario.probes.",
                    )
                )
                return
            engine.instrumentation.call(serial, "set_debug_mode", {"mode": mode})
            ctx.timeline.emit(
                "system", f"Configured debug probe mode='{mode}'", step_id=step.id
            )
            return

        if step.action == "backend.fault":
            if engine.backend is None:
                assertions.append(
                    AssertionResult(
                        step_id=step.id,
                        adapter="backend_fixture",
                        expression="backend.fault",
                        status=VerdictStatus.UNSUPPORTED,
                        evidence_level=EvidenceLevel.VERIFIED,
                        required=step.required,
                        message="Backend fixture is not configured in scenario.probes.",
                    )
                )
                return
            applied = engine.backend.configure_faults(step.params)
            backend_ref = engine.backend

            def _clear_backend_faults() -> None:
                backend_ref.configure_faults(
                    {
                        "delay_ms": 0,
                        "fail_next_n": 0,
                        "drop_after_commit": False,
                        "bug_mode": "none",
                    }
                )

            ctx.cleanup.push(f"backend:fault:{step.id}", _clear_backend_faults)
            ctx.timeline.emit(
                "fault",
                f"Configured backend fixture faults: {applied}",
                step_id=step.id,
                details=applied,
            )
            return

        if step.action == "ui.run":
            assert step.flow is not None
            flows_dir = resolve_asset_path(ctx.spec.driver.flows_dir, ctx.scenario_dir)
            flow_path = resolve_flow_path(step.flow, flows_dir, ctx.scenario_dir)
            params = {k: str(v) for k, v in step.params.items()}
            res = ui_adapter.run_flow(
                serial, flow_path, params, ctx.artifacts_dir, step.timeout_seconds
            )
            ctx.timeline.emit(
                "ui",
                f"UI flow '{step.flow}' ({res.driver}) -> {'ok' if res.success else res.error}",
                step_id=step.id,
            )
            if not res.success:
                assertions.append(
                    AssertionResult(
                        step_id=step.id,
                        adapter="ui",
                        expression=f"flow:{step.flow}",
                        status=VerdictStatus.FAIL,
                        evidence_level=EvidenceLevel.OBSERVED,
                        required=step.required,
                        message=res.error or "UI flow failed",
                    )
                )
            return

        if step.action == "assert":
            current_log = logcat.collect() if step.adapter == "system" else ""
            result = engine.evaluate(step, ctx, logcat_text=current_log)
            assertions.append(result)
            ctx.timeline.emit(
                "assertion",
                f"[{result.status.value}] {step.id}: {result.expression}",
                step_id=step.id,
                details={"actual": result.actual, "expected": result.expected},
            )
            return

        if step.action == "wait_for":
            deadline = time.monotonic() + step.timeout_seconds
            last_res: AssertionResult | None = None
            while True:
                current_log = logcat.collect() if step.source == "system" else ""
                last_res = engine.evaluate(step, ctx, logcat_text=current_log)
                if last_res.status == VerdictStatus.PASS:
                    break
                if time.monotonic() >= deadline:
                    if last_res.status == VerdictStatus.FAIL:
                        last_res.message = (
                            f"Timed out after {step.timeout_seconds}s: {last_res.message}"
                        )
                    break
                time.sleep(step.poll_interval_ms / 1000.0)

            assert last_res is not None
            assertions.append(last_res)
            ctx.timeline.emit(
                "assertion",
                f"wait_for [{last_res.status.value}] {step.id}: {last_res.expression}",
                step_id=step.id,
            )
            return

        if step.action == "evidence.capture":
            if step.screenshot:
                collector.capture_step_screenshot(self.adb, ctx, step.label or step.id)
            return

        if step.action == "sleep":
            assert step.duration_seconds is not None
            time.sleep(step.duration_seconds)
            ctx.timeline.emit(
                "system", f"Slept {step.duration_seconds}s", step_id=step.id
            )

    def _preflight_fault_support(
        self, spec: ScenarioSpec, caps: DeviceCapabilities
    ) -> list[str]:
        reasons: list[str] = []
        for step in spec.scenario.steps:
            if step.action == "fault.inject" and step.module:
                ctrl = self.fault_registry.get(step.module)
                if ctrl is None:
                    reasons.append(f"Unknown fault module '{step.module}' in step '{step.id}'.")
                    continue
                profile = step.profile or str(step.params.get("profile", "default"))
                check = ctrl.check_support(caps, profile, step.params)
                if not check.supported:
                    reasons.append(check.reason)
        return reasons

    def _resolve_ui_adapter(self, spec: ScenarioSpec) -> UIAutomationAdapter:
        if self._custom_ui_adapter is not None:
            return self._custom_ui_adapter
        if spec.driver.type == DriverType.ADB_UI:
            return AdbUiAdapter(self.adb)
        return MaestroAdapter()

    def _finalize_run(
        self,
        *,
        ctx: ExecutionContext,
        collector: EvidenceCollector,
        started_at: datetime,
        assertions: list[AssertionResult],
        unsupported_reasons: list[str],
        fatal_crashes: list[str],
        raw_logcat: str,
        cleanup_verified: bool,
        cleanup_errors: list[str],
    ) -> RunResult:
        finished_at = datetime.now(tz=UTC)
        status, diagnosis = aggregate_verdict(
            assertions,
            unsupported_reasons=unsupported_reasons,
            fatal_crashes=fatal_crashes,
        )
        redactor = collector.redactor
        redacted_timeline = [
            ev.model_copy(
                update={
                    "message": redactor.redact_text(ev.message),
                    "details": redactor.redact_value(ev.details),
                }
            )
            for ev in ctx.timeline.events
        ]

        result = RunResult(
            run_id=ctx.run_id,
            scenario_id=ctx.spec.scenario.id,
            scenario_version=ctx.spec.version,
            seed=ctx.spec.scenario.seed,
            status=status,
            diagnosis=redactor.redact_text(diagnosis),
            device=ctx.capabilities,
            app_package=ctx.spec.app.package,
            started_at=started_at,
            finished_at=finished_at,
            duration_seconds=round((finished_at - started_at).total_seconds(), 3),
            assertions=assertions,
            timeline=redacted_timeline,
            screenshots=ctx.screenshots,
            cleanup_verified=cleanup_verified,
            cleanup_errors=cleanup_errors,
            artifacts_dir=str(collector.run_dir),
        )
        collector.finalize_logs_and_metadata(self.adb, ctx, result, raw_logcat)
        write_json_report(result, collector.run_dir / "result.json")
        write_html_report(result, collector.run_dir / "report.html")
        return result

    @staticmethod
    def _install_interrupt_guard(cleanup: CleanupStack) -> Any:
        try:
            prev = signal.getsignal(signal.SIGINT)

            def _handler(signum: int, frame: Any) -> None:
                cleanup.run_all()
                raise KeyboardInterrupt

            signal.signal(signal.SIGINT, _handler)
            return prev
        except ValueError:
            # Non-main thread invocations (e.g. pytest worker threads) cannot set signal handlers.
            return None

    @staticmethod
    def _restore_interrupt_guard(prev: Any) -> None:
        if prev is not None:
            with contextlib.suppress(ValueError):
                signal.signal(signal.SIGINT, prev)
