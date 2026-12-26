"""Desk meeting tests: fake gateway only (no network, no quota)."""
import datetime as dt
import json
import os

import pytest
import yaml

from office.core.config import ROOT, load_env
from office.llm.gateway import LLMResult, LLMUnavailable
from office.research import desk, memo
from office.research import fact_sheet as fs
from office.research.meeting import MemorySink, run_meeting

UTC = dt.timezone.utc
FCFG = yaml.safe_load((ROOT / "config" / "factsheet.yaml").read_text(encoding="utf-8"))
MCFG = yaml.safe_load((ROOT / "config" / "meeting.yaml").read_text(encoding="utf-8"))
BOOKS = ["draftkings", "fanduel", "betmgm", "betrivers"]
TIP = dt.datetime(2099, 1, 11, 0, 30, tzinfo=UTC)


def _lines(ml, sp, tot):
    out = []
    for b in BOOKS:
        out += [{"bookmaker": b, "market": "moneyline", "side": "home", "point": None, "price_decimal": ml[0]},
                {"bookmaker": b, "market": "moneyline", "side": "away", "point": None, "price_decimal": ml[1]},
                {"bookmaker": b, "market": "spread", "side": "home", "point": sp, "price_decimal": 1.91},
                {"bookmaker": b, "market": "spread", "side": "away", "point": -sp, "price_decimal": 1.91},
                {"bookmaker": b, "market": "total", "side": "over", "point": tot, "price_decimal": 1.91},
                {"bookmaker": b, "market": "total", "side": "under", "point": tot, "price_decimal": 1.91}]
    return out


def sheet(big=False):
    ev = {"event_id": "ev1", "home_team": "Home FC", "away_team": "Away FC", "commence_time": TIP}
    base = {"snapshot_id": 1, "kind": "morning", "fetched_at": TIP - dt.timedelta(minutes=600),
            "lines": _lines((1.80, 2.10), -3.5, 224.5)}
    cur = _lines((2.05, 1.85), -1.5, 227.5) if big else _lines((1.80, 2.10), -3.0, 224.5)
    return fs.build(event=ev, lines=cur, snapshot={"snapshot_id": 2, "kind": "closing", "fetched_at": TIP - dt.timedelta(minutes=10)},
                    baseline=base, hoops=None, prev_tips={}, cfg=FCFG, consensus_books=BOOKS, min_books=2)


S = sheet()
P_HOME = S["market"]["moneyline"]["p_home"]


def analyst(lean="home", delta=2.0, cited=("market.moneyline.p_home",), reasoning="Spread eased a little, the market p_home is already high.", **kw):
    d = {"lean": lean, "delta_home_pp": delta, "cited": list(cited), "reasoning": reasoning,
         "blind_spots": ["injuries"], "confidence": "low"}
    d.update(kw)
    return json.dumps(d)


def skeptic(verdict="agree", flaws=()):
    return json.dumps({"verdict": verdict, "flaws": list(flaws), "missing_data": ["injury report"], "cited": []})


def rebuttal(concedes=False, delta=1.0):
    return json.dumps({"concedes": concedes, "revised_delta_home_pp": delta, "reasoning": "Still a small edge on the sheet."})


class FakeGW:
    """script: list of (text | Exception). Records role, avoid and prompts of every call."""

    def __init__(self, script, models=None):
        self.script, self.calls = list(script), []
        self.models = models or {"analyst": "gemini_x", "skeptic": "groq_y", "desk_writeup": "gemma_z"}

    def complete(self, role, system, user, *, department, priority=1, max_tokens=None, temperature=0.2, avoid=(), cache_minutes=None):
        self.calls.append({"role": role, "avoid": avoid, "system": system, "user": user, "priority": priority})
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return LLMResult(item, self.models[role], "id", "prov-" + role, 100, 50, 5)


def run(script, sh=None, cfg=None):
    gw, sink = FakeGW(script), MemorySink()
    res = run_meeting(gw, sh or S, {**MCFG, **(cfg or {})}, sink)
    return res, gw, sink


# ---------- validators ----------
def test_parse_json_handles_fences_and_garbage():
    assert memo.parse_json('```json\n{"a": 1}\n```')[0] == {"a": 1}
    assert memo.parse_json("sure! {\"a\": 2} hope that helps")[0] == {"a": 2}
    assert memo.parse_json("no json here")[0] is None and memo.parse_json("{broken")[0] is None


def test_unsupported_numbers_are_caught_and_sheet_numbers_pass():
    flat = fs.flatten(S)
    assert memo.unsupported_numbers("the home probability is about 54% after a 0.5 point move", flat, 3) == []
    assert memo.unsupported_numbers("the Lakers are 17-3 at home", flat, 3) == ["17"]       # 3 is a small integer, 17 is not on the sheet
    assert memo.unsupported_numbers("two books agree", flat, 3) == []


def test_analyst_validation_rules():
    ok = lambda **kw: memo.validate_analyst(json.loads(analyst(**kw)), S)  # noqa: E731
    assert ok()[0]["lean"] == "home"
    assert ok(delta=5.0)[0] is None                                              # beyond the 3 pp cap
    assert ok(lean="none", delta=1.0)[0] is None and ok(lean="home", delta=-1.0)[0] is None
    assert ok(cited=("made.up.key",))[0] is None and ok(cited=())[0] is None    # non-zero shift needs real citations
    assert ok(reasoning="He scored 41 last night")[0] is None                  # invented number
    assert ok(lean="none", delta=0.0, cited=())[0]["lean"] == "none"
    assert ok(blind_spots=[])[0] is None


def test_rebuttal_cannot_grow_or_flip():
    f = lambda r, d=2.0: memo.validate_rebuttal(json.loads(rebuttal(delta=r)), d, S)  # noqa: E731
    assert f(1.0)[0] and f(2.5)[0] is None and f(-1.0)[0] is None
    assert memo.validate_rebuttal(json.loads(rebuttal(concedes=True, delta=0.0)), 2.0, S)[0]["revised_delta_home_pp"] == 0


# ---------- the meeting ----------
def test_no_view_costs_one_call_and_changes_nothing():
    res, gw, _ = run([analyst("none", 0.0, ())])
    assert res["outcome"] == "no_view" and res["calls"] == 1 and res["decision"]["p_final_home"] == P_HOME


def test_approved_shift_is_applied_and_skeptic_avoids_the_analysts_model():
    res, gw, sink = run([analyst(), skeptic("agree"), "The desk approves a small shift toward home."])
    d = res["decision"]
    assert res["outcome"] == "approved" and d["delta_home_pp"] == 2.0 and d["p_final_home"] == pytest.approx(P_HOME + 0.02)
    assert gw.calls[1]["role"] == "skeptic" and gw.calls[1]["avoid"] == ("gemini_x",)
    assert [n["role"] for n in sink.notes] == ["fact_clerk", "analyst", "skeptic", "head_of_desk"]
    assert all(n["valid"] for n in sink.notes) and sink.notes[1]["prompt_hash"] and sink.notes[1]["model_key"] == "gemini_x"
    assert sink.meetings[0]["outcome"] == "approved"


def test_the_agents_never_see_results_or_closing_prices():
    _, gw, _ = run([analyst("none", 0.0, ())])
    text = gw.calls[0]["system"] + gw.calls[0]["user"]
    assert "market.moneyline.p_home" in text and "home_score" not in text and "final" not in text.lower().replace("p_final", "")


def test_invalid_memo_is_asked_again_with_the_problems_then_accepted():
    res, gw, sink = run([analyst(delta=9.0), analyst(delta=1.0), skeptic("agree"), "ok"])
    assert res["outcome"] == "approved" and res["decision"]["delta_home_pp"] == 1.0
    assert "outside the allowed range" in gw.calls[1]["user"]
    assert [n["valid"] for n in sink.notes if n["role"] == "analyst"] == [False, True]


def test_two_invalid_memos_means_no_view_not_a_guess():
    res, gw, _ = run([analyst(cited=("nope",)), analyst(cited=("nope",))])
    assert res["outcome"] == "no_view" and res["decision"]["delta_home_pp"] == 0 and res["calls"] == 2


def test_skeptic_veto_and_concession():
    res, _, _ = run([analyst(), skeptic("disagree", ["lean ignores the data quality warnings"]), rebuttal(True, 0.0), "x"])
    assert res["outcome"] == "rejected" and "conceded" in res["decision"]["reasons"][0]
    res, _, _ = run([analyst(), skeptic("disagree", ["too thin"]), rebuttal(False, 1.0), "x"])
    assert res["outcome"] == "rejected" and "still disagrees" in res["decision"]["reasons"][0]


def test_halve_option_after_unresolved_disagreement():
    res, _, _ = run([analyst(), skeptic("disagree", ["too thin"]), rebuttal(False, 1.0), "x"], cfg={"on_unresolved_disagreement": "halve"})
    assert res["outcome"] == "approved" and res["decision"]["delta_home_pp"] == 0.5


def test_big_market_move_stands_down_with_zero_llm_calls():
    big = sheet(big=True)
    assert big["movement"]["flag"] == "big"
    res, gw, sink = run([], sh=big)
    assert res["outcome"] == "stand_down" and gw.calls == [] and res["decision"]["delta_home_pp"] == 0


def test_no_llm_available_means_nothing_is_approved():
    res, _, _ = run([LLMUnavailable("role", ["all used up"])])
    assert res["outcome"] == "unavailable" and res["decision"]["status"] == "no_view" and res["decision"]["delta_home_pp"] == 0
    res, _, _ = run([analyst(), LLMUnavailable("role", ["all used up"])])            # no skeptic, no bet
    assert res["outcome"] == "unavailable" and res["decision"]["delta_home_pp"] == 0


def test_away_lean_lowers_the_home_probability_and_is_capped():
    res, _, _ = run([analyst("away", -3.0, ("market.moneyline.p_home",)), skeptic("agree"), "ok"])
    assert res["decision"]["p_final_home"] == pytest.approx(P_HOME - 0.03)
    assert abs(res["decision"]["p_final_home"] - P_HOME) <= 0.03 + 1e-9


def test_writeup_falls_back_to_the_template_when_it_invents_numbers():
    res, _, sink = run([analyst(), skeptic("agree"), "Approved because Home FC is 31-4 this season."])
    assert res["explanation"].startswith("Away FC @ Home FC: approved")
    assert sink.notes[-1]["content"]["explained_by"] == "template"


def test_desk_decide_is_pure_and_handles_missing_moneyline():
    s = json.loads(json.dumps(S))
    del s["market"]["moneyline"]
    assert desk.decide(s, None, None, None, MCFG)["status"] == "rejected"


load_env()
needs_db = pytest.mark.skipif(not os.environ.get("SUPABASE_DB_URL"), reason="no database configured")


@pytest.fixture()
def conn():
    from office.core.db import connect
    c = connect()
    for t in ("oa_events", "oa_snapshots", "meetings", "meeting_notes", "events"):
        c.execute(f"create temp table {t} (like public.{t} including all)")
    yield c
    c.rollback()
    c.close()


@needs_db
def test_pg_sink_stores_the_meeting_and_its_notes(conn):
    from office.research.meeting_store import PgSink
    conn.execute("insert into oa_events(event_id, commence_time, home_team, away_team) values ('ev1',%s,'Home FC','Away FC')", (TIP,))
    conn.execute("insert into oa_snapshots(snapshot_id, fetched_at, kind, markets, n_events, n_lines) values (2,%s,'closing','x',1,1)", (TIP,))
    res = run_meeting(FakeGW([analyst(), skeptic("agree"), "ok"]), S, MCFG, PgSink(conn))
    row = conn.execute("select outcome, delta_home_pp, p_final_home from meetings where meeting_id=%s", (res["meeting_id"],)).fetchone()
    assert row[0] == "approved" and float(row[1]) == 2.0
    roles = [r[0] for r in conn.execute("select role from meeting_notes where meeting_id=%s order by seq", (res["meeting_id"],)).fetchall()]
    assert roles == ["fact_clerk", "analyst", "skeptic", "head_of_desk"]
    assert conn.execute("select count(*) from events where target_type='meeting'").fetchone()[0] == 4


def test_template_note_is_capitalised_after_each_period():
    d = {"status": "no_view", "reasons": ["the analyst sees no reason to differ", "second reason."]}
    txt = desk.template_reason({"game": {"away": "A", "home": "H"}}, d)
    assert txt == "A @ H: no view. The analyst sees no reason to differ. Second reason."
