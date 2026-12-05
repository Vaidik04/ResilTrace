"""Machine-readable result.json writer and reader."""

from __future__ import annotations

from pathlib import Path

from resiltrace.core.models import RunResult


def write_json_report(result: RunResult, output_path: Path) -> Path:
    """Serialize a RunResult to pretty-printed JSON."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return output_path


def load_json_report(path: Path) -> RunResult:
    """Load a persisted result.json back into a typed RunResult."""
    return RunResult.model_validate_json(path.read_text(encoding="utf-8"))
