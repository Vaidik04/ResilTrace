"""Lightweight built-in UIAutomator + ADB input fallback adapter."""

from __future__ import annotations

import re
import shlex
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from resiltrace.adapters.ui_base import UIRunResult
from resiltrace.devices.adb import AdbClient

_BOUNDS_RE = re.compile(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]")


@dataclass(frozen=True)
class UiNode:
    """Parsed node from Android UIAutomator hierarchy XML."""

    text: str
    content_desc: str
    resource_id: str
    center_x: int
    center_y: int


def parse_ui_hierarchy(xml_text: str) -> list[UiNode]:
    """Extract clickable/readable nodes and center coordinates from UIAutomator XML."""
    root = ET.fromstring(xml_text)
    nodes: list[UiNode] = []
    for elem in root.iter("node"):
        bounds = elem.attrib.get("bounds", "")
        match = _BOUNDS_RE.fullmatch(bounds)
        if not match:
            continue
        x1, y1, x2, y2 = (int(g) for g in match.groups())
        nodes.append(
            UiNode(
                text=elem.attrib.get("text", ""),
                content_desc=elem.attrib.get("content-desc", ""),
                resource_id=elem.attrib.get("resource-id", ""),
                center_x=(x1 + x2) // 2,
                center_y=(y1 + y2) // 2,
            )
        )
    return nodes


def escape_adb_input_text(text: str) -> str:
    """Encode spaces as `%s` and shell-quote metacharacters for `adb shell input text`."""
    return shlex.quote(text.replace(" ", "%s"))


def interpolate_params(value: str, params: dict[str, str]) -> str:
    """Substitute `${key}` placeholders in flow steps with scenario parameters."""
    result = value
    for key, replacement in params.items():
        result = result.replace(f"${{{key}}}", str(replacement))
    return result


class AdbUiAdapter:
    """Fallback UI flow driver using `uiautomator dump` and `adb shell input`.

    Intended for environments without Maestro installed or simple smoke flows.
    """

    name = "adb_ui"

    def __init__(self, adb: AdbClient) -> None:
        self.adb = adb

    def check_available(self) -> tuple[bool, str]:
        return True, "Built-in ADB UIAutomator adapter ready"

    def dump_nodes(self, serial: str) -> list[UiNode]:
        remote_xml = "/sdcard/resiltrace_ui.xml"
        self.adb.shell(serial, f"uiautomator dump {remote_xml}", check=False)
        xml_text = self.adb.shell(serial, f"cat {remote_xml}", check=False)
        if not xml_text.lstrip().startswith("<"):
            return []
        return parse_ui_hierarchy(xml_text)

    def run_flow(
        self,
        serial: str,
        flow_path: Path,
        params: dict[str, str],
        artifacts_dir: Path,
        timeout_seconds: float,
    ) -> UIRunResult:
        t0 = time.monotonic()
        try:
            raw: Any = yaml.safe_load(flow_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            return UIRunResult(
                success=False,
                driver=self.name,
                flow_path=str(flow_path),
                duration_seconds=round(time.monotonic() - t0, 3),
                error=f"Failed to read ADB UI flow '{flow_path}': {exc}",
            )

        steps: list[dict[str, Any]] = raw.get("steps", []) if isinstance(raw, dict) else []
        observed: list[str] = []

        for step in steps:
            if time.monotonic() - t0 > timeout_seconds:
                return UIRunResult(
                    success=False,
                    driver=self.name,
                    flow_path=str(flow_path),
                    duration_seconds=round(time.monotonic() - t0, 3),
                    observed_texts=observed,
                    error=f"ADB UI flow exceeded {timeout_seconds}s timeout",
                )
            ok, err = self._execute_step(serial, step, params, observed)
            if not ok:
                return UIRunResult(
                    success=False,
                    driver=self.name,
                    flow_path=str(flow_path),
                    duration_seconds=round(time.monotonic() - t0, 3),
                    observed_texts=observed,
                    error=err,
                )

        return UIRunResult(
            success=True,
            driver=self.name,
            flow_path=str(flow_path),
            duration_seconds=round(time.monotonic() - t0, 3),
            observed_texts=observed,
        )

    def _execute_step(
        self,
        serial: str,
        step: dict[str, Any],
        params: dict[str, str],
        observed: list[str],
    ) -> tuple[bool, str | None]:
        if "tap_text" in step:
            target = interpolate_params(str(step["tap_text"]), params)
            node = self._wait_for_node(serial, text=target, timeout=8.0)
            if not node:
                return False, f"Element with text '{target}' not found on screen"
            self.adb.shell(serial, f"input tap {node.center_x} {node.center_y}", check=False)
            return True, None

        if "tap_id" in step:
            target_id = interpolate_params(str(step["tap_id"]), params)
            node = self._wait_for_node(serial, resource_id=target_id, timeout=8.0)
            if not node:
                return False, f"Element with resource-id '{target_id}' not found on screen"
            self.adb.shell(serial, f"input tap {node.center_x} {node.center_y}", check=False)
            return True, None

        if "input_text" in step:
            text = interpolate_params(str(step["input_text"]), params)
            escaped = escape_adb_input_text(text)
            self.adb.shell(serial, f"input text {escaped}", check=False)
            return True, None

        if "assert_text" in step:
            expected = interpolate_params(str(step["assert_text"]), params)
            node = self._wait_for_node(serial, text=expected, timeout=8.0)
            if not node:
                return False, f"Expected text '{expected}' not visible on screen"
            observed.append(expected)
            return True, None

        if "sleep" in step:
            time.sleep(float(step["sleep"]))
            return True, None

        if step.get("press_back"):
            self.adb.shell(serial, "input keyevent KEYCODE_BACK", check=False)
            return True, None

        return False, f"Unsupported adb_ui step directive: {step}"

    def _wait_for_node(
        self,
        serial: str,
        *,
        text: str | None = None,
        resource_id: str | None = None,
        timeout: float = 8.0,
    ) -> UiNode | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for node in self.dump_nodes(serial):
                if text and (text in node.text or text in node.content_desc):
                    return node
                if resource_id and resource_id in node.resource_id:
                    return node
            time.sleep(0.5)
        return None
