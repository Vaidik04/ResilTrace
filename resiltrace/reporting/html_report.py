"""Self-contained HTML report generator powered by Jinja2."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from resiltrace.core.models import RunResult

_TEMPLATE_DIR = Path(__file__).parent / "templates"


def _read_optional_tail(path: Path, max_lines: int = 120) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if len(lines) <= max_lines:
        return "\n".join(lines)
    return f"... ({len(lines) - max_lines} earlier lines truncated)\n" + "\n".join(
        lines[-max_lines:]
    )


def render_html_report(result: RunResult, artifacts_dir: Path | None = None) -> str:
    """Render a RunResult into a standalone human-readable HTML report."""
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("report.html.j2")
    logcat_tail = ""
    network_events_raw = ""
    device_events_raw = ""

    if artifacts_dir is not None:
        logs_dir = artifacts_dir / "logs"
        logcat_tail = _read_optional_tail(logs_dir / "logcat.txt")
        net_file = logs_dir / "network-events.json"
        if net_file.exists():
            network_events_raw = net_file.read_text(encoding="utf-8").strip()
        dev_file = logs_dir / "device-events.json"
        if dev_file.exists():
            device_events_raw = dev_file.read_text(encoding="utf-8").strip()

    return template.render(
        result=result,
        logcat_tail=logcat_tail,
        network_events_raw=network_events_raw,
        device_events_raw=device_events_raw,
    )


def write_html_report(result: RunResult, output_path: Path) -> Path:
    """Write the rendered HTML report to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = render_html_report(result, artifacts_dir=output_path.parent)
    output_path.write_text(rendered, encoding="utf-8")
    return output_path
