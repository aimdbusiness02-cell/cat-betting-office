"""Event stream: agents write what they really do; the office UI only renders these rows."""
from __future__ import annotations

import json
from typing import Any

import psycopg

# state -> speech-bubble icon (UI mapping lives in the front end)
STATES = {
    "working": "none",
    "waiting_data": "question",
    "debating": "chat",
    "sizing": "coin",
    "idle": "music",
    "budget_exhausted": "zzz",
}


def emit(conn: psycopg.Connection, *, agent: str, department: str, action: str, state: str,
         message: str | None = None, target_type: str | None = None, target_id: str | None = None,
         payload: dict[str, Any] | None = None, run_id: str | None = None,
         severity: str = "info") -> None:
    if state not in STATES:
        raise ValueError(f"unknown state {state!r}; allowed: {sorted(STATES)}")
    conn.execute(
        "insert into events (run_id, agent, department, action, state, target_type, target_id,"
        " message, payload, severity) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (run_id, agent, department, action, state, target_type, target_id, message,
         json.dumps(payload) if payload is not None else None, severity),
    )
