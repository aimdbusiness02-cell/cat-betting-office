"""Head of desk: plain rules, no LLM. Turns the memos into one decision about the probability shift.
Statuses: stand_down (market moved a lot: do not act), no_view (nothing to approve), rejected (the Skeptic won),
approved (a small shift survives review). Only 'approved' may change the probability the bettors use."""
from __future__ import annotations


def decide(sheet: dict, analyst: dict | None, skeptic: dict | None, rebuttal: dict | None, cfg: dict) -> dict:
    ml = sheet["market"].get("moneyline")
    cap_pp = sheet["limits"]["max_delta"] * 100
    out = {"status": "no_view", "delta_home_pp": 0.0, "p_market_home": None, "p_final_home": None, "reasons": []}
    if not ml:
        out["status"] = "rejected"
        out["reasons"].append("no moneyline consensus on the sheet: nothing to shift")
        return out
    p = ml["p_home"]
    out["p_market_home"] = out["p_final_home"] = p
    if sheet["movement"]["flag"] == "big":
        out["status"] = "stand_down"
        out["reasons"].append("big market move since the first price on file: " + sheet["movement"]["reason"])
        return out
    if analyst is None:
        out["reasons"].append("no valid analyst memo")
        return out
    if analyst["lean"] == "none" or analyst["delta_home_pp"] == 0:
        out["reasons"].append("the analyst sees no reason to differ from the market")
        return out
    delta = analyst["delta_home_pp"]
    if skeptic is None:
        out["status"] = "rejected"
        out["reasons"].append("no valid skeptic review: nothing is approved without one")
        return out
    if skeptic["verdict"] == "disagree":
        if rebuttal is not None and rebuttal["concedes"]:
            out["status"] = "rejected"
            out["reasons"].append("the analyst conceded the skeptic's objection")
            return out
        if cfg["on_unresolved_disagreement"] == "halve" and rebuttal is not None and rebuttal["revised_delta_home_pp"] != 0:
            delta = rebuttal["revised_delta_home_pp"] / 2
            out["reasons"].append("unresolved disagreement: the revised shift was halved")
        else:
            out["status"] = "rejected"
            out["reasons"].append("the skeptic still disagrees after the rebuttal: no shift")
            return out
    delta = max(-cap_pp, min(cap_pp, delta))
    p_final = max(p - cap_pp / 100, min(p + cap_pp / 100, p + delta / 100))
    p_final = max(cfg["p_floor"], min(cfg["p_ceiling"], p_final))
    out.update(status="approved", delta_home_pp=round(delta, 4), p_final_home=round(p_final, 4))
    out["reasons"].append(f"shift of {delta:+g} pp to the home win probability survived review")
    return out


def template_reason(sheet: dict, d: dict) -> str:
    g = sheet["game"]
    base = f"{g['away']} @ {g['home']}: {d['status'].replace('_', ' ')}."
    reasons = [r[:1].upper() + r[1:] for r in d["reasons"]]
    return base + " " + ". ".join(r.rstrip(".") for r in reasons) + "."
