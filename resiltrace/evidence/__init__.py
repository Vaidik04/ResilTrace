"""Evidence collection, logcat crash scanning, screenshot capture, and redaction."""

from resiltrace.evidence.collector import EvidenceCollector, create_run_id
from resiltrace.evidence.logcat import LogcatCapture, scan_logcat_crashes
from resiltrace.evidence.redactor import ArtifactRedactor
from resiltrace.evidence.screenshots import capture_screenshot

__all__ = [
    "ArtifactRedactor",
    "EvidenceCollector",
    "LogcatCapture",
    "capture_screenshot",
    "create_run_id",
    "scan_logcat_crashes",
]
