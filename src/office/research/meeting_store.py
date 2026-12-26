"""Writes meetings and their notes to the database and the event stream. Does not commit."""
from __future__ import annotations

import json

from office.core.events import emit

AGENT = {"fact_clerk": ("fact_clerk", "stats", "working"), "analyst": ("analyst", "research", "debating"),
         "skeptic": ("skeptic", "research", "debating"), "analyst_rebuttal": ("analyst", "research", "debating"),
         "head_of_desk": ("head_of_desk", "management", "working")}


class PgSink:
    def __init__(self, conn):
        self.conn = conn

    def start(self, event_id, snapshot_id, sheet_hash) -> int:
        return self.conn.execute("insert into meetings(event_id, snapshot_id, sheet_hash) values (%s,%s,%s) returning meeting_id",
                                 (event_id, snapshot_id, sheet_hash)).fetchone()[0]

    def note(self, meeting_id, seq, role, content, *, model_key=None, provider=None, prompt_hash=None, valid=True,
             problems=None, tokens_in=None, tokens_out=None) -> None:
        self.conn.execute(
            "insert into meeting_notes(meeting_id, seq, role, model_key, provider, prompt_hash, valid, problems, content,"
            " tokens_in, tokens_out) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (meeting_id, seq, role, model_key, provider, prompt_hash, valid,
             json.dumps(problems) if problems else None, json.dumps(content) if content is not None else None,
             tokens_in, tokens_out))
        agent, dept, state = AGENT[role]
        emit(self.conn, agent=agent, department=dept, action=f"memo_{role}", state=state, target_type="meeting",
             target_id=str(meeting_id), severity="info" if valid else "warn",
             message=f"{role}: " + ("valid" if valid else "rejected: " + "; ".join(problems or [])[:160]))

    def finish(self, meeting_id, outcome, p_market, p_final, delta, summary) -> None:
        self.conn.execute(
            "update meetings set finished_at=now(), outcome=%s, p_market_home=%s, p_final_home=%s, delta_home_pp=%s, summary=%s"
            " where meeting_id=%s", (outcome, p_market, p_final, delta, summary, meeting_id))
