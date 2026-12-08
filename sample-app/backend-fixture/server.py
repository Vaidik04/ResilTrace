"""Local FastAPI + SQLite backend fixture for Offline Notes sync & idempotency tests."""

from __future__ import annotations

import argparse
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import uvicorn
from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel


class NotePayload(BaseModel):
    client_id: str
    title: str
    body: str = ""
    version: int = 1


class FaultConfigPayload(BaseModel):
    delay_ms: int = 0
    fail_next_n: int = 0
    drop_after_commit: bool = False
    bug_mode: str = "none"  # none | duplicate_on_retry


@dataclass
class _FixtureState:
    delay_ms: int = 0
    fail_next_n: int = 0
    drop_after_commit: bool = False
    bug_mode: str = "none"


def create_app(db_path: str = ":memory:") -> FastAPI:
    """Construct the Offline Notes test backend with verification & fault hooks."""
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    lock = threading.Lock()
    state = _FixtureState()

    with conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                client_id TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                version INTEGER NOT NULL,
                idempotency_key TEXT,
                created_at TEXT NOT NULL
            )
            """
        )

    app = FastAPI(title="ResilTrace Offline Notes Backend Fixture")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/notes")
    def list_notes() -> list[dict[str, Any]]:
        with lock:
            rows = conn.execute(
                "SELECT id, client_id, title, body, version, created_at FROM notes ORDER BY id ASC"
            ).fetchall()
            return [dict(row) for row in rows]

    @app.post("/notes")
    def upsert_note(
        payload: NotePayload,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> Response:
        with lock:
            if state.delay_ms > 0:
                time.sleep(state.delay_ms / 1000.0)

            if state.fail_next_n > 0:
                state.fail_next_n -= 1
                raise HTTPException(status_code=503, detail="Simulated transient backend error")

            effective_key = idempotency_key or payload.client_id
            now = datetime.now(tz=UTC).isoformat()

            if state.bug_mode != "duplicate_on_retry":
                existing = conn.execute(
                    "SELECT id FROM notes WHERE client_id = ? LIMIT 1",
                    (payload.client_id,),
                ).fetchone()
                if existing is not None:
                    conn.execute(
                        "UPDATE notes SET title = ?, body = ?, version = ? WHERE id = ?",
                        (payload.title, payload.body, payload.version, existing["id"]),
                    )
                    conn.commit()
                    if state.drop_after_commit:
                        state.drop_after_commit = False
                        raise HTTPException(
                            status_code=502,
                            detail="Simulated connection drop after commit",
                        )
                    return Response(
                        content='{"status":"updated","deduplicated":true}',
                        media_type="application/json",
                        status_code=200,
                    )

            conn.execute(
                """
                INSERT INTO notes (client_id, title, body, version, idempotency_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.client_id,
                    payload.title,
                    payload.body,
                    payload.version,
                    effective_key,
                    now,
                ),
            )
            conn.commit()

            if state.drop_after_commit:
                state.drop_after_commit = False
                raise HTTPException(
                    status_code=502,
                    detail="Simulated connection drop after server commit",
                )

            return Response(
                content='{"status":"created","deduplicated":false}',
                media_type="application/json",
                status_code=201,
            )

    @app.post("/_resiltrace/reset")
    def reset_fixture() -> dict[str, bool]:
        with lock:
            conn.execute("DELETE FROM notes")
            conn.commit()
            state.delay_ms = 0
            state.fail_next_n = 0
            state.drop_after_commit = False
            state.bug_mode = "none"
        return {"reset": True}

    @app.get("/_resiltrace/verify")
    def verify_client_record(client_id: str | None = None) -> dict[str, Any]:
        with lock:
            if client_id is None:
                rows = conn.execute(
                    "SELECT id, client_id, title, body, version, created_at "
                    "FROM notes ORDER BY id ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT id, client_id, title, body, version, created_at "
                    "FROM notes WHERE client_id = ? ORDER BY id ASC",
                    (client_id,),
                ).fetchall()
            records = [dict(row) for row in rows]
        return {
            "client_id": client_id,
            "count": len(records),
            "total_count": len(records),
            "records": records,
        }

    @app.post("/_resiltrace/faults")
    def configure_faults(cfg: FaultConfigPayload) -> dict[str, Any]:
        with lock:
            state.delay_ms = cfg.delay_ms
            state.fail_next_n = cfg.fail_next_n
            state.drop_after_commit = cfg.drop_after_commit
            state.bug_mode = cfg.bug_mode
        return {
            "delay_ms": state.delay_ms,
            "fail_next_n": state.fail_next_n,
            "drop_after_commit": state.drop_after_commit,
            "bug_mode": state.bug_mode,
        }

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ResilTrace Offline Notes backend fixture.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--db", default=":memory:")
    args = parser.parse_args()
    uvicorn.run(create_app(db_path=args.db), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
