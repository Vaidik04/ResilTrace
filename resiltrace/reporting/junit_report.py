"""JUnit XML report exporter for CI systems (GitHub Actions, GitLab CI, Jenkins)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from resiltrace.core.models import RunResult, VerdictStatus


def render_junit_xml(results: list[RunResult]) -> str:
    """Serialize one or more RunResults into standard JUnit XML."""
    failures = sum(1 for r in results if r.status == VerdictStatus.FAIL)
    errors = sum(1 for r in results if r.status == VerdictStatus.INCONCLUSIVE)
    skipped = sum(1 for r in results if r.status == VerdictStatus.UNSUPPORTED)
    total_time = round(sum(r.duration_seconds for r in results), 3)

    suites = ET.Element("testsuites")
    suite = ET.SubElement(
        suites,
        "testsuite",
        attrib={
            "name": "resiltrace",
            "tests": str(len(results)),
            "failures": str(failures),
            "errors": str(errors),
            "skipped": str(skipped),
            "time": f"{total_time:.3f}",
        },
    )

    for res in results:
        case = ET.SubElement(
            suite,
            "testcase",
            attrib={
                "classname": res.app_package,
                "name": res.scenario_id,
                "time": f"{res.duration_seconds:.3f}",
            },
        )
        if res.status == VerdictStatus.FAIL:
            fail_el = ET.SubElement(
                case, "failure", attrib={"message": res.diagnosis, "type": "InvariantViolation"}
            )
            fail_el.text = f"run_id={res.run_id} seed={res.seed}\n{res.diagnosis}"
        elif res.status == VerdictStatus.INCONCLUSIVE:
            err_el = ET.SubElement(
                case, "error", attrib={"message": res.diagnosis, "type": "InconclusiveRun"}
            )
            err_el.text = f"run_id={res.run_id} seed={res.seed}\n{res.diagnosis}"
        elif res.status == VerdictStatus.UNSUPPORTED:
            ET.SubElement(
                case, "skipped", attrib={"message": res.diagnosis}
            )

    ET.indent(suites, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(
        suites, encoding="unicode"
    ) + "\n"


def write_junit_report(results: list[RunResult], output_path: Path) -> Path:
    """Write JUnit XML summary for one or more runs to `output_path`."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_junit_xml(results), encoding="utf-8")
    return output_path
