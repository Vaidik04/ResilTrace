"""UI automation, instrumentation probe, and backend fixture adapters."""

from resiltrace.adapters.adb_ui import AdbUiAdapter
from resiltrace.adapters.backend import BackendFixtureAdapter
from resiltrace.adapters.instrumentation import InstrumentationAdapter
from resiltrace.adapters.maestro import MaestroAdapter
from resiltrace.adapters.ui_base import UIAutomationAdapter, UIRunResult

__all__ = [
    "AdbUiAdapter",
    "BackendFixtureAdapter",
    "InstrumentationAdapter",
    "MaestroAdapter",
    "UIAutomationAdapter",
    "UIRunResult",
]
