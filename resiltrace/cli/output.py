"""Rich terminal formatting helpers and exit code mapping."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from resiltrace.core.models import DeviceCapabilities, RunResult, VerdictStatus

console = Console()

VERDICT_EXIT_CODES: dict[VerdictStatus, int] = {
    VerdictStatus.PASS: 0,
    VerdictStatus.FAIL: 1,
    VerdictStatus.INCONCLUSIVE: 3,
    VerdictStatus.UNSUPPORTED: 4,
}

_STATUS_COLORS: dict[VerdictStatus, str] = {
    VerdictStatus.PASS: "green",
    VerdictStatus.FAIL: "red",
    VerdictStatus.INCONCLUSIVE: "yellow",
    VerdictStatus.UNSUPPORTED: "bright_black",
}


def exit_code_for_verdict(status: VerdictStatus) -> int:
    """Map the 4-state verdict to stable CI exit codes."""
    return VERDICT_EXIT_CODES.get(status, 1)


def print_devices_table(devices: list[DeviceCapabilities]) -> None:
    table = Table(title="Connected Android Targets")
    table.add_column("Serial", style="cyan")
    table.add_column("Type")
    table.add_column("Model")
    table.add_column("API")
    table.add_column("Emu Console")
    table.add_column("Doze / Perms")

    for d in devices:
        kind = "Emulator" if d.is_emulator else ("Physical (Root)" if d.is_rooted else "Physical")
        emu = "ready" if d.emulator_console_available else "-"
        doze_label = "yes" if d.doze_supported else "no"
        perm_label = "yes" if d.runtime_permissions_supported else "no"
        dp = f"{doze_label} / {perm_label}"
        table.add_row(d.serial, kind, d.model, str(d.api_level), emu, dp)

    console.print(table)


def print_run_summary(result: RunResult) -> None:
    color = _STATUS_COLORS.get(result.status, "white")
    header = (
        f"[bold {color}]{result.status.value}[/bold {color}] — {result.scenario_id}\n"
        f"{result.diagnosis}\n\n"
        f"Run ID:   {result.run_id}\n"
        f"Device:   {result.device.serial} ({result.device.model}, API {result.device.api_level})\n"
        f"Seed:     {result.seed}\n"
        f"Duration: {result.duration_seconds}s\n"
        f"Cleanup:  {'verified' if result.cleanup_verified else 'incomplete'}\n"
        f"Report:   {result.artifacts_dir}\\report.html"
    )
    console.print(Panel(header, title="ResilTrace Result", border_style=color))

    if result.assertions:
        table = Table(title="Assertions")
        table.add_column("Step")
        table.add_column("Adapter")
        table.add_column("Proof")
        table.add_column("Status")
        table.add_column("Message")
        for a in result.assertions:
            c = _STATUS_COLORS.get(a.status, "white")
            table.add_row(
                a.step_id,
                a.adapter,
                a.evidence_level.value,
                f"[{c}]{a.status.value}[/{c}]",
                a.message,
            )
        console.print(table)


def print_runs_table(runs: list[RunResult]) -> None:
    """Display a summary table of recorded runs sorted newest-first."""
    table = Table(title="ResilTrace Run History")
    table.add_column("Run ID", style="cyan")
    table.add_column("Scenario")
    table.add_column("Status")
    table.add_column("Seed")
    table.add_column("Device")
    table.add_column("Duration")

    for r in runs:
        c = _STATUS_COLORS.get(r.status, "white")
        table.add_row(
            r.run_id,
            r.scenario_id,
            f"[{c}]{r.status.value}[/{c}]",
            str(r.seed),
            r.device.serial,
            f"{r.duration_seconds}s",
        )
    console.print(table)
