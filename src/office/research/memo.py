"""Prompts, strict JSON parsing and validation for desk memos. PURE. A memo is only accepted if every cited key exists on
the fact sheet and every number in its text can be found on the sheet (so a model cannot invent a statistic)."""
from __future__ import annotations

import json
import re

from office.research.fact_sheet import flatten

NUM = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
LEANS = ("home", "away", "none")

ANALYST_SYSTEM = """You are the Analyst at a paper-betting desk (no real money). You receive a fact sheet about ONE NBA game.
The market probability is your baseline and the market is usually right. You may only suggest a small shift to the HOME
team's win probability, at most {cap} percentage points either way.
Answer with ONE JSON object and nothing else:
{{"lean": "home" | "away" | "none",
  "delta_home_pp": number from -{cap} to {cap} (percentage points added to the home team's win probability; 0 when lean is "none"; positive only when lean is "home", negative only when lean is "away"),
  "cited": [exact fact keys from the sheet that support the shift],
  "reasoning": "at most 500 characters",
  "blind_spots": [things you cannot see that could change this],
  "confidence": "low" | "medium" | "high"}}
Rules: use ONLY the facts given. Every number in your reasoning must appear on the sheet. Cite keys exactly as written.
You cannot see injuries, lineups, player data or news and must not claim anything about them. If nothing on the sheet justifies
a shift, answer lean "none" with delta 0: that is the expected answer most of the time."""

SKEPTIC_SYSTEM = """You are the Skeptic at a paper-betting desk. You receive a fact sheet and the Analyst's memo. Your job is to find
the strongest reason NOT to act on it. Agree only if the shift is small, supported by cited sheet facts, and consistent with the
movement flag and data quality notes. Disagree if the memo cites facts that do not support the lean, ignores a warning, overstates,
or relies on anything not on the sheet.
Answer with ONE JSON object and nothing else:
{"verdict": "agree" | "disagree",
 "flaws": [at most 5 short strings; at least one when you disagree],
 "missing_data": [data that would be needed to be confident],
 "cited": [exact fact keys your points rely on]}
Every number you mention must appear on the sheet."""

REBUTTAL_SYSTEM = """You are the Analyst. The Skeptic disagreed with your memo. You may concede, or shrink your shift toward zero
if you still see something on the sheet. You may NOT increase it.
Answer with ONE JSON object and nothing else:
{"concedes": true | false,
 "revised_delta_home_pp": number (same sign as before or 0, smaller in size than before; 0 if you concede),
 "reasoning": "at most 300 characters; every number must appear on the sheet"}"""

WRITEUP_SYSTEM = """You write the desk's decision note: two plain sentences for a human reader, from the decision data given.
Do not change the decision. Do not add facts. Every number you use must appear in the data."""


def fact_lines(sheet: dict) -> str:
    flat = flatten(sheet)
    body = "\n".join(f"{k} = {v}" for k, v in sorted(flat.items()))
    return (body + "\n\nblind spots (not on the sheet): " + "; ".join(sheet["blind_spots"])
            + ("\ndata quality: " + "; ".join(sheet["data_quality"]) if sheet["data_quality"] else ""))


def analyst_prompt(sheet: dict, problems: list[str] | None = None) -> tuple[str, str]:
    cap = round(sheet["limits"]["max_delta"] * 100, 2)
    user = "FACT SHEET\n" + fact_lines(sheet)
    if problems:
        user += "\n\nYour previous answer was rejected for these reasons; fix them and answer again:\n- " + "\n- ".join(problems)
    return ANALYST_SYSTEM.format(cap=f"{cap:g}"), user


def skeptic_prompt(sheet: dict, analyst: dict, problems: list[str] | None = None) -> tuple[str, str]:
    user = "FACT SHEET\n" + fact_lines(sheet) + "\n\nANALYST MEMO\n" + json.dumps(analyst, ensure_ascii=False)
    if problems:
        user += "\n\nYour previous answer was rejected for these reasons; fix them and answer again:\n- " + "\n- ".join(problems)
    return SKEPTIC_SYSTEM, user


def rebuttal_prompt(sheet: dict, analyst: dict, skeptic: dict) -> tuple[str, str]:
    user = ("FACT SHEET\n" + fact_lines(sheet) + "\n\nYOUR MEMO\n" + json.dumps(analyst, ensure_ascii=False)
            + "\n\nSKEPTIC\n" + json.dumps(skeptic, ensure_ascii=False))
    return REBUTTAL_SYSTEM, user


def parse_json(text: str) -> tuple[dict | None, str | None]:
    """The first JSON object in the text (models sometimes wrap it in code fences or add a sentence)."""
    if not text:
        return None, "empty answer"
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b <= a:
        return None, "no JSON object found"
    try:
        obj = json.loads(text[a:b + 1])
    except json.JSONDecodeError as e:
        return None, f"invalid JSON: {e.msg}"
    return (obj, None) if isinstance(obj, dict) else (None, "JSON is not an object")


def allowed_numbers(flat: dict) -> list[float]:
    out: list[float] = []
    for v in flat.values():
        if isinstance(v, bool):
            continue
        if isinstance(v, (int, float)):
            out += [abs(float(v)), abs(float(v)) * 100]
        elif isinstance(v, str):
            out += [float(m) for m in NUM.findall(v)]
    return out


def unsupported_numbers(text: str, flat: dict, small_ok: int = 3) -> list[str]:
    allowed = allowed_numbers(flat)
    bad = []
    for m in NUM.findall(text or ""):
        x = float(m)
        if x == int(x) and x <= small_ok:
            continue
        if not any(abs(x - a) <= max(0.051, 0.006 * a) for a in allowed):
            bad.append(m)
    return bad


def _str_list(v, field: str, problems: list[str], max_items: int, max_len: int) -> list[str]:
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        problems.append(f"{field} must be a list of strings")
        return []
    if len(v) > max_items:
        problems.append(f"{field} has more than {max_items} items")
    return [x[:max_len] for x in v[:max_items]]


def _check_text(label: str, text: str, flat: dict, small_ok: int, problems: list[str]) -> None:
    bad = unsupported_numbers(text, flat, small_ok)
    if bad:
        problems.append(f"{label} uses numbers that are not on the fact sheet: {', '.join(bad)}")


def _check_cited(cited: list[str], flat: dict, problems: list[str]) -> None:
    unknown = [k for k in cited if k not in flat]
    if unknown:
        problems.append("cited keys not on the fact sheet: " + ", ".join(unknown))


def validate_analyst(obj: dict, sheet: dict, small_ok: int = 3) -> tuple[dict | None, list[str]]:
    flat, problems = flatten(sheet), []
    cap = sheet["limits"]["max_delta"] * 100
    lean = obj.get("lean")
    if lean not in LEANS:
        problems.append('lean must be "home", "away" or "none"')
    d = obj.get("delta_home_pp")
    if isinstance(d, bool) or not isinstance(d, (int, float)):
        problems.append("delta_home_pp must be a number")
        d = 0.0
    d = float(d)
    if abs(d) > cap + 1e-9:
        problems.append(f"delta_home_pp {d:g} is outside the allowed range of +/-{cap:g}")
    if lean == "none" and d != 0:
        problems.append('lean "none" requires delta_home_pp 0')
    if lean == "home" and d <= 0:
        problems.append('lean "home" requires a positive delta_home_pp')
    if lean == "away" and d >= 0:
        problems.append('lean "away" requires a negative delta_home_pp')
    cited = _str_list(obj.get("cited", []), "cited", problems, 8, 80)
    _check_cited(cited, flat, problems)
    if d != 0 and not cited:
        problems.append("a non-zero shift must cite at least one fact key")
    reasoning = obj.get("reasoning")
    if not isinstance(reasoning, str) or not reasoning.strip():
        problems.append("reasoning is required")
        reasoning = ""
    if len(reasoning) > 600:
        problems.append("reasoning is longer than 500 characters")
    _check_text("reasoning", reasoning, flat, small_ok, problems)
    blind = _str_list(obj.get("blind_spots", []), "blind_spots", problems, 6, 160)
    if not blind:
        problems.append("blind_spots must name at least one thing you cannot see")
    if obj.get("confidence") not in ("low", "medium", "high"):
        problems.append('confidence must be "low", "medium" or "high"')
    if problems:
        return None, problems
    return {"lean": lean, "delta_home_pp": d, "cited": cited, "reasoning": reasoning.strip(), "blind_spots": blind,
            "confidence": obj["confidence"]}, []


def validate_skeptic(obj: dict, sheet: dict, small_ok: int = 3) -> tuple[dict | None, list[str]]:
    flat, problems = flatten(sheet), []
    verdict = obj.get("verdict")
    if verdict not in ("agree", "disagree"):
        problems.append('verdict must be "agree" or "disagree"')
    flaws = _str_list(obj.get("flaws", []), "flaws", problems, 5, 240)
    missing = _str_list(obj.get("missing_data", []), "missing_data", problems, 6, 160)
    cited = _str_list(obj.get("cited", []), "cited", problems, 8, 80)
    _check_cited(cited, flat, problems)
    if verdict == "disagree" and not flaws:
        problems.append("a disagreement must list at least one flaw")
    for f in flaws:
        _check_text("a flaw", f, flat, small_ok, problems)
    if problems:
        return None, problems
    return {"verdict": verdict, "flaws": flaws, "missing_data": missing, "cited": cited}, []


def validate_rebuttal(obj: dict, original_delta: float, sheet: dict, small_ok: int = 3) -> tuple[dict | None, list[str]]:
    flat, problems = flatten(sheet), []
    concedes = obj.get("concedes")
    if not isinstance(concedes, bool):
        problems.append("concedes must be true or false")
    r = obj.get("revised_delta_home_pp")
    if isinstance(r, bool) or not isinstance(r, (int, float)):
        problems.append("revised_delta_home_pp must be a number")
        r = 0.0
    r = float(r)
    if concedes is True:
        r = 0.0
    if abs(r) > abs(original_delta) + 1e-9:
        problems.append("the revised shift may not be larger than the original")
    if r != 0 and original_delta != 0 and (r > 0) != (original_delta > 0):
        problems.append("the revised shift must keep the original sign or be 0")
    text = obj.get("reasoning", "")
    if not isinstance(text, str) or not text.strip():
        problems.append("reasoning is required")
        text = ""
    _check_text("reasoning", text, flat, small_ok, problems)
    if problems:
        return None, problems
    return {"concedes": concedes, "revised_delta_home_pp": r, "reasoning": text.strip()}, []
