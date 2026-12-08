"""Integration tests for the Offline Notes backend fixture & BackendFixtureAdapter."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from fastapi.testclient import TestClient


def _load_fixture_module():
    server_path = (
        Path(__file__).resolve().parents[2] / "sample-app" / "backend-fixture" / "server.py"
    )
    spec = importlib.util.spec_from_file_location("offline_notes_fixture", server_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_backend_fixture_idempotency_and_duplicate_bug_detection() -> None:
    mod = _load_fixture_module()
    app = mod.create_app(":memory:")
    client = TestClient(app)

    # Simulate server committing note-1042 then dropping response -> client retries.
    client.post("/_resiltrace/faults", json={"drop_after_commit": True, "bug_mode": "none"})
    r1 = client.post(
        "/notes",
        json={"client_id": "note-1042", "title": "Field Inspection", "body": "Offline entry"},
        headers={"Idempotency-Key": "note-1042"},
    )
    assert r1.status_code == 502

    r2 = client.post(
        "/notes",
        json={"client_id": "note-1042", "title": "Field Inspection", "body": "Offline entry"},
        headers={"Idempotency-Key": "note-1042"},
    )
    assert r2.status_code == 200

    # Verify logical count is exactly 1 after retry recovery (both filtered and summary).
    verify_ok = client.get("/_resiltrace/verify", params={"client_id": "note-1042"}).json()
    assert verify_ok["count"] == 1
    verify_summary = client.get("/_resiltrace/verify").json()
    assert verify_summary["total_count"] == 1

    # Now enable duplicate_on_retry bug and verify count becomes 2.
    client.post("/_resiltrace/reset")
    client.post("/_resiltrace/faults", json={"bug_mode": "duplicate_on_retry"})
    client.post("/notes", json={"client_id": "note-dup", "title": "Dup"})
    client.post("/notes", json={"client_id": "note-dup", "title": "Dup"})
    verify_dup = client.get("/_resiltrace/verify", params={"client_id": "note-dup"}).json()
    assert verify_dup["count"] == 2
