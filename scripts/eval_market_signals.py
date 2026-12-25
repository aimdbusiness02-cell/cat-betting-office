"""Does a market-derived stand-in for injury/lineup news predict results BEYOND the closing price?
Reads only the CC BY 4.0 CSV (Edward Glush / Bet Better, Mendeley Data 5mygfmbjsj). No database, no network.

    python scripts/eval_market_signals.py [path-to-csv]

Signals tested (all built from past closing prices and the schedule; none is an injury report):
  shock      market-implied margin minus what the team's own market history predicts (a "the market sees a change" flag)
  rest_diff  home rest minus away rest (days, capped)
  b2b_diff   home back-to-back minus away back-to-back
  placebo    the shock shuffled within each season: carries no information, so it must NOT look significant
Hyper-parameters are chosen on the tune seasons only. Everything is judged on the later seasons.
"""
import datetime as dt
import json
import pathlib
import sys

import numpy as np
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import ROOT  # noqa: E402
from office.model import market_signals as ms  # noqa: E402
from office.model import walkforward as wf  # noqa: E402
from office.model.strength import GameRow, moneyline_probs  # noqa: E402
from office.sports.nba import market_csv  # noqa: E402

T_BAR = 2.5   # several features are tested at once, so a single |t| of 2 is not enough


def main():
    cfg = yaml.safe_load(open(ROOT / "config" / "model.yaml"))
    me, sg = cfg["market_eval"], cfg["market_signals"]
    path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / me["csv"]
    games, problems = market_csv.load(path)
    games = [g for g in games if g.n_books >= me["min_books"]]
    print(f"== File: {path.name}   games kept: {len(games)}   dropped rows: {len(problems)}")
    tune_ids = {g.game_id for g in games if g.season in me["tune_seasons"]}
    later = [g for g in games if g.game_id not in tune_ids]
    print(f"   tune seasons {me['tune_seasons']}: {len(tune_ids)} games;  evaluation seasons: {len(later)} games")

    counts = ms.rest_value_counts(games)
    print("\n== Rest column as supplied by the dataset (value: games)  [None = missing]")
    print("   " + ", ".join(f"{k}: {v}" for k, v in counts.items()))
    known = [k for k in counts if k is not None]
    use_rest = bool(known)
    b2b_value = min(known) if use_rest else None
    if use_rest:
        print(f"   ASSUMPTION: the smallest value ({b2b_value}) means a back-to-back. If this column counts something else, "
              "tell Claude before trusting the b2b result.")
    else:
        print("   no rest values in the file: rest features skipped")

    # 1. scale of the market's probabilities, then ratings built from market-implied margins (tune seasons only)
    tune = [g for g in games if g.game_id in tune_ids]
    sigma = ms.sigma_from_market([g.p_market for g in tune], [g.margin for g in tune])
    t0, t1 = min(g.date for g in tune), max(g.date for g in tune)
    mr = sg["market_ratings"]
    best = ms.tune_market_ratings(games, sigma=sigma, lam_grid=mr["lambda_grid"], halflife_grid=mr["halflife_grid"],
                                  start=t0, end=t1, min_games=mr["min_games_before_predicting"])
    print(f"\n== Market-implied ratings (tuned on tune seasons only)\n   points per z-unit of the market's probability: {sigma:.2f}"
          f"\n   chosen lambda={best['lambda']} halflife={best['halflife']}  n={best['n']}  rmse vs market-implied margin={best['rmse']:.2f}")
    if best["lambda"] in (min(mr["lambda_grid"]), max(mr["lambda_grid"])):
        print("   NOTE: lambda is at the edge of the grid")

    shocks = ms.market_shocks(games, sigma=sigma, lam=best["lambda"], halflife=best["halflife"],
                              min_games=mr["min_games_before_predicting"])
    s_later = np.array([shocks[g.game_id] for g in later if g.game_id in shocks])
    a = np.abs(s_later)
    print(f"\n== The market-surprise flag on the evaluation seasons (n={len(s_later)})"
          f"\n   typical size (sd) {s_later.std():.2f} pts;  90% of games are within {np.percentile(a, 90):.1f} pts;"
          f"  above 3 pts: {np.mean(a > 3):.0%};  above 5 pts: {np.mean(a > 5):.0%}")
    per = ms.shock_persistence(later, shocks)
    print(f"   persistence: a team's surprise in one game vs its next: r={per['r']:+.2f} (95% {per['lo']:+.2f}..{per['hi']:+.2f}, n={per['n']})"
          "\n   (clearly above 0 means the market keeps seeing the same change for a while, as with an absence; "
          "near 0 means mostly noise)")

    recs = ms.build_records(games, shocks, cap=sg["rest_cap_days"], b2b_value=b2b_value if use_rest else -1,
                            seed=sg["placebo_seed"]) if use_rest else []
    if not use_rest:   # no rest columns: shock and placebo only, using a neutral rest so the records can be built
        recs = []
        for g in games:
            if g.game_id in shocks:
                recs.append({"id": g.game_id, "season": g.season, "y": g.home_won, "p_market": g.p_market,
                             "shock": shocks[g.game_id], "rest_diff": 0.0, "b2b_diff": 0.0, "placebo": 0.0})
        rng = np.random.default_rng(sg["placebo_seed"])
        for season in {r["season"] for r in recs}:
            idx = [i for i, r in enumerate(recs) if r["season"] == season]
            v = np.array([recs[i]["shock"] for i in idx])
            rng.shuffle(v)
            for i, x in zip(idx, v):
                recs[i]["placebo"] = float(x)
    names = ["shock", "rest_diff", "b2b_diff", "placebo"] if use_rest else ["shock", "placebo"]
    recs_later = [r for r in recs if r["id"] not in tune_ids]

    print(f"\n== Does any signal add to the closing price?  logit(win) ~ a + b*logit(market) + c*signal   (evaluation seasons, n={len(recs_later)})")
    table = ms.coef_table(recs_later, names)
    for row in table:
        flag = ""
        if row["name"] in names:
            flag = "   <-- visible" if abs(row["t"]) >= T_BAR else ""
        print(f"   {row['name']:14} {row['coef']:+.4f}  (se {row['se']:.4f}, t={row['t']:+.1f}){flag}")
    print(f"   |t| below {T_BAR} = within noise. The placebo must stay within noise; if it does not, the test itself is broken.")

    print(f"\n== Out-of-sample: fit on {me['blend_fit_seasons']}, test on {me['test_seasons']}")
    oos = ms.out_of_sample(recs_later, names, me["blend_fit_seasons"], me["test_seasons"])
    if oos:
        g = oos["gain_vs_recalibrated_market"]
        print(f"   fit n={oos['n_fit']}, test n={oos['n_test']};  log loss: market {oos['ll_market_raw']:.4f}, "
              f"recalibrated market {oos['ll_market_recalibrated']:.4f}, with signals {oos['ll_with_features']:.4f}")
        print(f"   gain from signals {g['gain']:+.4f} (se {g['se']:.4f}, t={g['t']:+.1f})   positive would mean the signals help")
    else:
        print("   not enough games in the configured seasons")

    # 2. does the market surprise tell us when OUR results-based numbers are least reliable?
    rm = sg["results_model"]
    rows = [GameRow(g.game_id, g.date, g.home, g.away, False, g.margin) for g in games]
    e0, e1 = min(g.date for g in later), max(g.date for g in later)
    preds = wf.run(rows, lam=rm["lambda"], halflife_days=rm["halflife_days"], start=e0, end=e1,
                   min_games=me["min_games_before_predicting"])
    p_model = {p.game_id: moneyline_probs(p.mu, rm["sigma"])[0] for p in preds}
    print(f"\n== Is our results-based model worse when the market is surprised?  (groups by size of surprise, n={len(p_model)})")
    sd = ms.stand_down_table(recs_later, p_model, sg["stand_down_buckets"])
    print("   group  games  |surprise| pts      log loss: model  market   model minus market (se)")
    for r in sd:
        g = r["model_vs_market"]
        print(f"   {r['bucket']:5d}  {r['n']:5d}  {r['abs_shock_min']:4.1f} .. {r['abs_shock_max']:4.1f}        "
              f"{r['ll_model']:.4f}  {r['ll_market']:.4f}   {g['gain']:+.4f} ({g['se']:.4f})")
    print("   If the last group is much more negative than the first, 'pass when the market is surprised' is justified.")

    print("\n== Verdict")
    for row in table:
        if row["name"] in ("shock", "rest_diff", "b2b_diff"):
            print(f"   {row['name']:10} " + ("VISIBLE beyond the closing price: needs confirming on more data before use"
                                             if abs(row["t"]) >= T_BAR else "no evidence it adds to the closing price"))
    pl = next(r for r in table if r["name"] == "placebo")
    print("   placebo    " + ("WARNING: placebo looks significant, do not trust any result above" if abs(pl["t"]) >= T_BAR else "within noise, as it should be"))
    print("   Note: this tests against the CLOSING price. A signal could still help against our earlier prices; that is measured later with our own snapshots.")

    out = ROOT / "data" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"market_signals_{dt.date.today()}.json"
    f.write_text(json.dumps({"sigma": sigma, "ratings": best, "persistence": per, "coefficients": table,
                             "out_of_sample": oos, "stand_down": sd, "rest_values": {str(k): v for k, v in counts.items()}},
                            indent=2, default=float))
    print(f"\nreport written: {f}")


if __name__ == "__main__":
    main()
