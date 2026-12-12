"""Unit tests for UIAutomator XML parsing, probe call decoding, and backend fixture."""

from __future__ import annotations

from unittest.mock import MagicMock

import httpx
import pytest

from resiltrace.adapters.adb_ui import (
    escape_adb_input_text,
    interpolate_params,
    parse_ui_hierarchy,
)
from resiltrace.adapters.backend import BackendFixtureAdapter
from resiltrace.adapters.instrumentation import (
    InstrumentationAdapter,
    ProbeError,
    parse_content_call_output,
)
from resiltrace.core.models import BackendFixtureConfig


def test_parse_ui_hierarchy_and_interpolate() -> None:
    xml = (
        "<hierarchy rotation='0'>"
        "<node text='Save Note' resource-id='com.resiltrace.offlinenotes:id/save' "
        "content-desc='' bounds='[100,200][300,280]'/>"
        "</hierarchy>"
    )
    nodes = parse_ui_hierarchy(xml)
    assert len(nodes) == 1
    assert nodes[0].text == "Save Note"
    assert (nodes[0].center_x, nodes[0].center_y) == (200, 240)
    assert interpolate_params("Note ${client_id}", {"client_id": "n-1"}) == "Note n-1"


def test_parse_content_call_bundle_output() -> None:
    raw = 'Result: Bundle[{result={"outbox": {"pendingCount": 1}, "notes": {"totalCount": 1}}}]'
    parsed = parse_content_call_output(raw)
    assert parsed["outbox"]["pendingCount"] == 1
    assert parsed["notes"]["totalCount"] == 1


def test_instrumentation_refuses_non_debuggable_app() -> None:
    adb = MagicMock()
    adb.is_package_debuggable.return_value = False
    adapter = InstrumentationAdapter(adb, "com.example.release")
    with pytest.raises(ProbeError, match="not debuggable"):
        adapter.inspect_snapshot("emulator-5554")


def test_backend_fixture_adapter_with_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/_resiltrace/verify":
            cid = request.url.params.get("client_id")
            return httpx.Response(200, json={"client_id": cid, "count": 1})
        if request.url.path == "/_resiltrace/reset":
            return httpx.Response(200, json={"reset": True})
        if request.url.path == "/_resiltrace/faults":
            return httpx.Response(200, json={"drop_after_commit": True})
        return httpx.Response(404)

    adapter = BackendFixtureAdapter(
        BackendFixtureConfig(),
        transport=httpx.MockTransport(handler),
    )
    adapter.reset()
    fault_res = adapter.configure_faults({"drop_after_commit": True})
    assert fault_res["drop_after_commit"] is True
    res = adapter.verify_client_record("note-1042")
    assert res == {"client_id": "note-1042", "count": 1}
    adapter.close()


def test_escape_adb_input_text_handles_quotes_and_spaces() -> None:
    assert escape_adb_input_text("Offline Note") == "Offline%sNote"
    escaped = escape_adb_input_text("It's & ok")
    assert "%s" in escaped
    assert escaped.startswith("'")
