"""Typer CLI entrypoint for ResilTrace."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from resiltrace import __version__
from resiltrace.cli.commands import (
    cleanup_cmd,
    devices_cmd,
    doctor_cmd,
    init_cmd,
    replay_cmd,
    report_cmd,
    run_cmd,
    runs_cmd,
    validate_cmd,
)

app = typer.Typer(
    name="resiltrace",
    help="Android reliability testing and recovery verification framework.",
    no_args_is_help=True,
)


@app.callback(invoke_without_command=True)
def version_callback(
    version: Annotated[
        bool,
        typer.Option("--version", "-V", help="Show ResilTrace version and exit."),
    ] = False,
) -> None:
    if version:
        typer.echo(f"resiltrace {__version__}")
        raise typer.Exit(code=0)


@app.command("doctor")
def doctor() -> None:
    """Check local ADB, emulator, Python, and UI driver tooling."""
    doctor_cmd()


@app.command("devices")
def devices() -> None:
    """List attached Android devices and detected fault capabilities."""
    devices_cmd()


@app.command("init")
def init(
    path: Annotated[Path, typer.Argument(help="Target directory to scaffold.")] = Path("."),
) -> None:
    """Scaffold starter scenarios and flow files in a project."""
    init_cmd(path)


@app.command("validate")
def validate(
    scenario: Annotated[Path, typer.Argument(help="Path to scenario YAML file.")],
) -> None:
    """Validate a scenario definition and referenced assets."""
    validate_cmd(scenario)


@app.command("run")
def run(
    scenario: Annotated[Path, typer.Argument(help="Path to scenario YAML file.")],
    device: Annotated[
        str | None, typer.Option("--device", "-d", help="Target ADB device serial.")
    ] = None,
    seed: Annotated[
        int | None, typer.Option("--seed", help="Override scenario deterministic RNG seed.")
    ] = None,
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Directory for evidence bundles.")
    ] = Path("resiltrace-results"),
    no_cleanup: Annotated[
        bool, typer.Option("--no-cleanup", help="Skip automatic post-run device restoration.")
    ] = False,
    junit: Annotated[
        Path | None, typer.Option("--junit", help="Optional path to write JUnit XML results.")
    ] = None,
) -> None:
    """Execute a reliability scenario or directory suite against an Android target."""
    run_cmd(
        scenario,
        device=device,
        seed=seed,
        output_dir=output,
        no_cleanup=no_cleanup,
        junit_path=junit,
    )


@app.command("replay")
def replay(
    run_ref: Annotated[str, typer.Argument(help="Run ID, path, or 'latest'.")],
    device: Annotated[
        str | None, typer.Option("--device", "-d", help="Override target ADB device serial.")
    ] = None,
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Directory containing run bundles.")
    ] = Path("resiltrace-results"),
) -> None:
    """Re-run a previous execution with its frozen scenario and seed."""
    replay_cmd(run_ref, device=device, output_dir=output)


@app.command("report")
def report(
    run_ref: Annotated[str, typer.Argument(help="Run ID, path, or 'latest'.")] = "latest",
    fmt: Annotated[str, typer.Option("--format", "-f", help="html, json, or junit.")] = "html",
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Directory containing run bundles.")
    ] = Path("resiltrace-results"),
    open_browser: Annotated[
        bool, typer.Option("--open", help="Open HTML report in default browser.")
    ] = False,
) -> None:
    """View or regenerate a report from an existing run bundle."""
    report_cmd(run_ref, fmt=fmt, output_dir=output, open_browser=open_browser)


@app.command("runs")
def runs(
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Directory containing run bundles.")
    ] = Path("resiltrace-results"),
    limit: Annotated[
        int, typer.Option("--limit", "-n", help="Maximum recent runs to display.")
    ] = 20,
) -> None:
    """List past scenario runs and their verdicts."""
    runs_cmd(output_dir=output, limit=limit)


@app.command("cleanup")
def cleanup(
    device: Annotated[
        str | None, typer.Option("--device", "-d", help="Target ADB device serial.")
    ] = None,
) -> None:
    """Emergency reset for device network, Doze, battery, and rotation state."""
    cleanup_cmd(device=device)


if __name__ == "__main__":
    app()
