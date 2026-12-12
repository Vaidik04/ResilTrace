"""Typer command handlers for the ResilTrace CLI."""

from __future__ import annotations

import shutil
import sys
import webbrowser
from pathlib import Path

import typer
from rich.table import Table

from resiltrace import __version__
from resiltrace.adapters.maestro import MaestroAdapter
from resiltrace.cli.output import (
    console,
    exit_code_for_verdict,
    print_devices_table,
    print_run_summary,
    print_runs_table,
)
from resiltrace.core.executor import ScenarioExecutor
from resiltrace.core.models import VerdictStatus
from resiltrace.core.scenario import ScenarioLoadError, load_scenario, validate_scenario_assets
from resiltrace.devices.adb import AdbClient, AdbCommandError
from resiltrace.devices.capabilities import probe_capabilities
from resiltrace.devices.emulator import read_console_auth_token
from resiltrace.devices.manager import DeviceManager, DeviceSelectionError
from resiltrace.faults.registry import emergency_restore_device
from resiltrace.reporting.html_report import write_html_report
from resiltrace.reporting.json_report import load_json_report
from resiltrace.reporting.junit_report import render_junit_xml, write_junit_report


def doctor_cmd() -> None:
    """Verify local Python, ADB, Android Emulator, and Maestro prerequisites."""
    table = Table(title=f"ResilTrace Environment Doctor (v{__version__})")
    table.add_column("Check")
    table.add_column("Status")
    table.add_column("Details")

    critical_ok = True
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    py_ok = sys.version_info >= (3, 11)
    if not py_ok:
        critical_ok = False
    table.add_row("Python >= 3.11", "[green]OK[/green]" if py_ok else "[red]FAIL[/red]", py_ver)

    adb = AdbClient()
    try:
        online = adb.list_devices()
        adb_ok = True
        adb_detail = f"{adb.adb_path} ({len(online)} attached)"
    except AdbCommandError as exc:
        adb_ok = False
        critical_ok = False
        adb_detail = str(exc)
    table.add_row("ADB", "[green]OK[/green]" if adb_ok else "[red]FAIL[/red]", adb_detail)

    token = read_console_auth_token()
    table.add_row(
        "Emulator Console Token",
        "[green]OK[/green]" if token else "[yellow]WARN[/yellow]",
        "Found ~/.emulator_console_auth_token"
        if token
        else "Token missing; start an emulator once to generate it.",
    )

    maestro_ok, maestro_msg = MaestroAdapter().check_available()
    table.add_row(
        "Maestro CLI (optional)",
        "[green]OK[/green]" if maestro_ok else "[yellow]WARN[/yellow]",
        maestro_msg,
    )

    java_path = shutil.which("java")
    table.add_row(
        "Java (for Android builds)",
        "[green]OK[/green]" if java_path else "[yellow]WARN[/yellow]",
        java_path or "java not found on PATH",
    )

    console.print(table)
    if not critical_ok:
        raise typer.Exit(code=1)


def devices_cmd() -> None:
    """List attached Android emulators and physical devices with detected capabilities."""
    mgr = DeviceManager()
    try:
        online = mgr.list_online_devices()
    except AdbCommandError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    if not online:
        console.print("[yellow]No online Android devices or emulators attached.[/yellow]")
        return

    caps = [probe_capabilities(mgr.adb, d.serial) for d in online]
    print_devices_table(caps)


def init_cmd(target_dir: Path = Path(".")) -> None:
    """Initialize starter scenarios/ and flows/ directories in the workspace."""
    scenarios_dir = target_dir / "scenarios"
    flows_dir = target_dir / "flows"
    scenarios_dir.mkdir(parents=True, exist_ok=True)
    flows_dir.mkdir(parents=True, exist_ok=True)

    starter_flow = flows_dir / "smoke.adb.yaml"
    if not starter_flow.exists():
        starter_flow.write_text(
            "steps:\n  - sleep: 1.0\n",
            encoding="utf-8",
        )

    starter_scenario = scenarios_dir / "smoke-offline.yaml"
    if not starter_scenario.exists():
        starter_scenario.write_text(
            """version: 1
app:
  package: com.example.myapp
  install_mode: never
  clear_data_before_run: false
driver:
  type: adb_ui
  flows_dir: ../flows
scenario:
  id: smoke-offline
  description: Starter offline connectivity resilience check
  seed: 1042
  steps:
    - id: launch
      action: app.launch
    - id: go_offline
      action: fault.inject
      module: offline
      profile: airplane_disconnect
    - id: run_flow
      action: ui.run
      flow: smoke.adb.yaml
    - id: snap_offline
      action: evidence.capture
      label: offline
    - id: back_online
      action: fault.restore
      module: offline
    - id: no_crash
      action: assert
      adapter: system
      check: app.crashed == false
""",
            encoding="utf-8",
        )

    console.print(f"[green]Initialized ResilTrace files in {target_dir.resolve()}[/green]")


def _collect_scenario_paths(scenario_path: Path) -> list[Path]:
    if scenario_path.is_dir():
        targets = sorted(
            p for p in scenario_path.rglob("*") if p.is_file() and p.suffix in (".yaml", ".yml")
        )
        if not targets:
            console.print(f"[red]No scenario YAML files found in {scenario_path}[/red]")
            raise typer.Exit(code=2)
        return targets
    return [scenario_path]


def validate_cmd(scenario_path: Path) -> None:
    """Validate scenario YAML schema, probe config, and referenced APK/flow paths."""
    targets = _collect_scenario_paths(scenario_path)
    had_errors = False

    for path in targets:
        try:
            spec = load_scenario(path)
        except ScenarioLoadError as exc:
            console.print(f"[red]{exc}[/red]")
            had_errors = True
            continue

        issues = validate_scenario_assets(spec, path)
        if issues:
            for issue in issues:
                console.print(
                    f"[red]{path}: Asset error [{issue.location}]: {issue.message}[/red]"
                )
            had_errors = True
            continue

        console.print(
            f"[green]Valid scenario:[/green] {spec.scenario.id} "
            f"({len(spec.scenario.steps)} steps, seed={spec.scenario.seed})"
        )

    if had_errors:
        raise typer.Exit(code=2)


_VERDICT_SEVERITY: dict[VerdictStatus, int] = {
    VerdictStatus.PASS: 0,
    VerdictStatus.FAIL: 1,
    VerdictStatus.INCONCLUSIVE: 2,
    VerdictStatus.UNSUPPORTED: 3,
}


def run_cmd(
    scenario_path: Path,
    device: str | None = None,
    seed: int | None = None,
    output_dir: Path = Path("resiltrace-results"),
    no_cleanup: bool = False,
    junit_path: Path | None = None,
) -> None:
    """Execute a scenario YAML file or directory suite against an Android target."""
    targets = _collect_scenario_paths(scenario_path)

    loaded = []
    for path in targets:
        try:
            loaded.append((path, load_scenario(path)))
        except ScenarioLoadError as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=2) from exc

    executor = ScenarioExecutor()
    results = []
    for path, spec in loaded:
        try:
            result = executor.execute(
                spec,
                path,
                device_serial=device,
                seed_override=seed,
                output_root=output_dir,
                skip_cleanup=no_cleanup,
            )
        except (DeviceSelectionError, AdbCommandError) as exc:
            console.print(f"[red]{exc}[/red]")
            raise typer.Exit(code=1) from exc
        results.append(result)
        print_run_summary(result)

    if len(results) > 1:
        print_runs_table(results)

    if junit_path is not None:
        written = write_junit_report(results, junit_path)
        console.print(f"JUnit XML written: {written}")

    worst = max(results, key=lambda r: _VERDICT_SEVERITY.get(r.status, 1))
    raise typer.Exit(code=exit_code_for_verdict(worst.status))


def replay_cmd(
    run_ref: str,
    device: str | None = None,
    output_dir: Path = Path("resiltrace-results"),
) -> None:
    """Replay a previous run using its saved scenario.yaml and deterministic seed."""
    run_dir = _resolve_run_dir(run_ref, output_dir)
    scenario_file = run_dir / "scenario.yaml"
    result_file = run_dir / "result.json"
    if not scenario_file.exists() or not result_file.exists():
        console.print(f"[red]Incomplete run bundle at {run_dir}[/red]")
        raise typer.Exit(code=2)

    prior = load_json_report(result_file)
    spec = load_scenario(scenario_file)
    executor = ScenarioExecutor()
    result = executor.execute(
        spec,
        scenario_file,
        device_serial=device or prior.device.serial,
        seed_override=prior.seed,
        output_root=output_dir,
    )
    print_run_summary(result)
    raise typer.Exit(code=exit_code_for_verdict(result.status))


def report_cmd(
    run_ref: str = "latest",
    fmt: str = "html",
    output_dir: Path = Path("resiltrace-results"),
    open_browser: bool = False,
) -> None:
    """Inspect or regenerate a report from an existing run bundle."""
    run_dir = _resolve_run_dir(run_ref, output_dir)
    result_file = run_dir / "result.json"
    if not result_file.exists():
        console.print(f"[red]Missing result.json in {run_dir}[/red]")
        raise typer.Exit(code=2)

    result = load_json_report(result_file)
    if fmt == "json":
        console.print_json(result.model_dump_json(indent=2))
        return
    if fmt == "junit":
        typer.echo(render_junit_xml([result]))
        return

    html_path = write_html_report(result, run_dir / "report.html")
    print_run_summary(result)
    console.print(f"HTML report ready: {html_path}")
    if open_browser:
        webbrowser.open(html_path.resolve().as_uri())


def runs_cmd(
    output_dir: Path = Path("resiltrace-results"),
    limit: int = 20,
) -> None:
    """List past scenario executions stored under `output_dir`."""
    if not output_dir.exists():
        console.print(f"[yellow]No results directory found at {output_dir}.[/yellow]")
        return

    loaded = []
    for entry in sorted((p for p in output_dir.iterdir() if p.is_dir()), reverse=True):
        result_file = entry / "result.json"
        if not result_file.exists():
            continue
        try:
            loaded.append(load_json_report(result_file))
        except Exception:  # noqa: BLE001 — skip corrupted/partial folders
            continue
        if len(loaded) >= limit:
            break

    if not loaded:
        console.print(f"[yellow]No completed runs found in {output_dir}.[/yellow]")
        return

    print_runs_table(loaded)


def cleanup_cmd(device: str | None = None) -> None:
    """Manually restore network, Doze, battery, and rotation overrides on a device."""
    mgr = DeviceManager()
    try:
        caps = mgr.resolve_device(device)
    except (DeviceSelectionError, AdbCommandError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    actions = emergency_restore_device(mgr.adb, caps.serial)
    for item in actions:
        console.print(f"[green]- {item}[/green]")


def _resolve_run_dir(run_ref: str, output_dir: Path) -> Path:
    direct = Path(run_ref)
    if direct.is_dir():
        return direct
    if direct.is_file() and direct.name == "result.json":
        return direct.parent

    if run_ref == "latest":
        if not output_dir.exists():
            console.print(f"[red]No results directory found at {output_dir}[/red]")
            raise typer.Exit(code=2)
        candidates = sorted((p for p in output_dir.iterdir() if p.is_dir()), reverse=True)
        if not candidates:
            console.print(f"[red]No recorded runs under {output_dir}[/red]")
            raise typer.Exit(code=2)
        return candidates[0]

    candidate = output_dir / run_ref
    if candidate.is_dir():
        return candidate
    console.print(f"[red]Run bundle not found: {run_ref}[/red]")
    raise typer.Exit(code=2)
