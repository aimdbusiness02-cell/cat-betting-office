"""The desk meeting: Analyst memo -> Skeptic review (a different model/provider) -> at most one rebuttal -> Head of desk
(plain rules). Every step is written to a sink, so the office UI can show real activity. Works with any object that has the
Gateway's `complete` method, which is how it is tested with fake models. If an LLM is needed and none is available, the
meeting ends 'unavailable' and nothing is approved."""
from __future__ import annotations

import hashlib
import json

from office.llm.gateway import LLMUnavailable
from office.research import desk, memo
from office.research import fact_sheet as fs

DEPT = "research"


class MemorySink:
    """Collects notes in memory (tests, dry runs)."""

    def __init__(self):
        self.meetings: list[dict] = []
        self.notes: list[dict] = []

    def start(self, event_id, snapshot_id, sheet_hash) -> int:
        self.meetings.append({"event_id": event_id, "snapshot_id": snapshot_id, "sheet_hash": sheet_hash})
        return len(self.meetings)

    def note(self, meeting_id, seq, role, content, **kw) -> None:
        self.notes.append({"meeting_id": meeting_id, "seq": seq, "role": role, "content": content, **kw})

    def finish(self, meeting_id, outcome, p_market, p_final, delta, summary) -> None:
        self.meetings[meeting_id - 1].update(outcome=outcome, p_market=p_market, p_final=p_final, delta=delta, summary=summary)


def _hash(system: str, user: str) -> str:
    return hashlib.sha256((system + "\n" + user).encode("utf-8")).hexdigest()[:16]


class _Unavailable(Exception):
    pass


def run_meeting(gw, sheet: dict, cfg: dict, sink, *, priority: int = 1) -> dict:
    g = sheet["game"]
    mid = sink.start(g["event_id"], sheet["as_of"]["snapshot_id"], fs.sheet_hash(sheet))
    state = {"seq": 0, "calls": 0}
    small = cfg["small_integers_ok"]

    def note(role, content, res=None, system="", user="", valid=True, problems=None):
        state["seq"] += 1
        sink.note(mid, state["seq"], role, content, model_key=getattr(res, "model_key", None),
                  provider=getattr(res, "provider", None), prompt_hash=_hash(system, user) if system else None,
                  valid=valid, problems=problems or None, tokens_in=getattr(res, "tokens_in", None),
                  tokens_out=getattr(res, "tokens_out", None))

    def ask(gw_role, note_role, build, validate, avoid=()):
        problems: list[str] | None = None
        for _ in range(cfg["max_attempts_per_memo"]):
            system, user = build(problems)
            try:
                res = gw.complete(gw_role, system, user, department=DEPT, priority=priority,
                                  max_tokens=cfg["memo_max_tokens"], temperature=0.2, avoid=avoid)
            except LLMUnavailable as e:
                note(note_role, None, valid=False, problems=["no LLM available: " + "; ".join(e.reasons)[:300]])
                raise _Unavailable from None
            state["calls"] += 1
            obj, err = memo.parse_json(res.text)
            clean, problems = (None, [err]) if err else validate(obj)
            note(note_role, clean if clean else {"raw": (res.text or "")[:600]}, res, system, user, valid=bool(clean),
                 problems=problems)
            if clean:
                return clean, res
        return None, res

    def finish(analyst, skeptic, rebuttal, unavailable=False):
        d = desk.decide(sheet, analyst, skeptic, rebuttal, cfg)
        if unavailable:
            d["reasons"].append("an LLM was needed and none was available: nothing approved")
        text, by = desk.template_reason(sheet, d), "template"
        if not unavailable and d["status"] in ("approved", "rejected"):
            try:
                system, user = memo.WRITEUP_SYSTEM, json.dumps({"decision": d, "game": g}, ensure_ascii=False)
                res = gw.complete("desk_writeup", system, user, department=DEPT, priority=2,
                                  max_tokens=cfg["writeup_max_tokens"], temperature=0.2)
                state["calls"] += 1
                flat = dict(fs.flatten(sheet))
                flat.update({f"decision.{k}": v for k, v in d.items() if isinstance(v, (int, float, str))})
                if res.text.strip() and not memo.unsupported_numbers(res.text, flat, small):
                    text, by = res.text.strip(), "llm"
            except LLMUnavailable:
                pass
        note("head_of_desk", {"decision": d, "explanation": text, "explained_by": by})
        outcome = "unavailable" if unavailable else d["status"]
        sink.finish(mid, outcome, d["p_market_home"], d["p_final_home"], d["delta_home_pp"], text)
        return {"meeting_id": mid, "outcome": outcome, "decision": d, "calls": state["calls"], "explanation": text}

    note("fact_clerk", {"sheet_hash": fs.sheet_hash(sheet), "movement_flag": sheet["movement"]["flag"],
                        "data_quality": sheet["data_quality"]})
    if "moneyline" not in sheet["market"] or (cfg["skip_llm_when_big_move"] and sheet["movement"]["flag"] == "big"):
        return finish(None, None, None)                      # nothing to shift, or stand down: no quota spent
    try:
        analyst, a_res = ask("analyst", "analyst", lambda p: memo.analyst_prompt(sheet, p),
                             lambda o: memo.validate_analyst(o, sheet, small))
        if analyst is None or analyst["lean"] == "none":
            return finish(analyst, None, None)
        skeptic, _ = ask("skeptic", "skeptic", lambda p: memo.skeptic_prompt(sheet, analyst, p),
                         lambda o: memo.validate_skeptic(o, sheet, small), avoid=(a_res.model_key,))
        rebuttal = None
        if skeptic is not None and skeptic["verdict"] == "disagree":
            s_sys, s_user = memo.rebuttal_prompt(sheet, analyst, skeptic)
            rebuttal, _ = ask("analyst", "analyst_rebuttal", lambda p: (s_sys, s_user + (
                "\n\nYour previous answer was rejected for these reasons; fix them and answer again:\n- " + "\n- ".join(p) if p else "")),
                lambda o: memo.validate_rebuttal(o, analyst["delta_home_pp"], sheet, small))
        return finish(analyst, skeptic, rebuttal)
    except _Unavailable:
        return finish(None, None, None, unavailable=True)
