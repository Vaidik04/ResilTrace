"""Self-contained HTML report generator powered by Jinja2."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from resiltrace.core.models import RunResult

_TEMPLATE_DIR = Path(__file__).parent / "templates"


def render_html_report(result: RunResult) -> str:
    """Render a RunResult into a standalone human-readable HTML report."""
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    template = env.get_template("report.html.j2")
    return template.render(result=result)


def write_html_report(result: RunResult, output_path: Path) -> Path:
    """Write the rendered HTML report to disk."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_html_report(result), encoding="utf-8")
    return output_path
