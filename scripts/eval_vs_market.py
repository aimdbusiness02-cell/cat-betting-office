"""Compare the team-strength model with the market's closing moneyline probabilities. Reads only the CSV: no
database, no network, no NBA.com data. Data: CC BY 4.0, Edward Glush / Bet Better (Mendeley Data 5mygfmbjsj).

    python scripts/eval_vs_market.py [path-to-csv]

Steps (parameters are chosen on the tune seasons only, then frozen):
 1. validate the file;  2. tune lambda/halflife/sigma on the tune seasons;  3. walk-forward predictions for every
 later season;  4. log loss / Brier of model vs market vs home-rate baseline;  5. does the model add anything to the
 market?  A blend is fitted on the blend seasons and tested on the test season.
"""
import collections
import datetime as dt
import json
import pathlib
import sys

import numpy as np
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import ROOT  # noqa: E402
from office.model import market as mk  # noqa: E402
from office.model import walkforward as wf  # noqa: E402
from office.model.strength import GameRow, moneyline_probs, prepare  # noqa: E402
from office.sports.nba import market_csv  # noqa: E402


def main():
    cfg = yaml.safe_load(open(ROOT / "config" / "model.yaml"))["market_eval"]
    path = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / cfg["csv"]
    games, problems = market_csv.load(path)
    print(f"== File: {path.name}\n   rows kept: {len(games)}   rows dropped: {len(problems)}")
    for p in problems[:10]:
        print("   dropped:", p)
    teams = sorted({g.home for g in games} | {g.away for g in games})
    print(f"   dates {games[0].date} .. {games[-1].date}   teams: {len(teams)}" + ("" if len(teams) == 30 else "   <-- expected 30, check names"))
    low = [g for g in games if g.n_books < cfg["min_books"]]
    print(f"   games with fewer than {cfg['min_books']} books: {len(low)}")
    per = collections.Counter(g.season for g in games)
    span = {s: (min(g.date for g in games if g.season == s), max(g.date for g in games if g.season == s)) for s in per}
    print("   games per season (a full regular season is 1230; more means playoffs/play-in are included):")
    for s in sorted(per):
        print(f"     {s}: {per[s]:5d}   {span[s][0]} .. {span[s][1]}")
    games = [g for g in games if g.n_books >= cfg["min_books"]]

    rows = [GameRow(g.game_id, g.date, g.home, g.away, False, g.margin) for g in games]
    prep = prepare(rows)
    season_of = {g.game_id: g.season for g in games}
    by_id = {g.game_id: g for g in games}
    tune = [g.date for g in games if g.season in cfg["tune_seasons"]]
    t0, t1 = min(tune), max(tune)

    print(f"\n== Tuning on {cfg['tune_seasons']} ({t0} .. {t1})")
    best = None
    for lam in cfg["lambda_grid"]:
        for hl in cfg["halflife_days_grid"]:
            preds = wf.run(rows, lam=lam, halflife_days=hl, start=t0, end=t1,
                           min_games=cfg["min_games_before_predicting"], prep=prep)
            r = wf.rmse(preds)
            if best is None or r < best["rmse"]:
                best = {"lambda": lam, "halflife": hl, "rmse": r, "n": len(preds), "preds": preds}
    sigma = wf.best_sigma_for_win_probability(best["preds"])
    print(f"   chosen: lambda={best['lambda']} halflife={best['halflife']}  n={best['n']}  rmse={best['rmse']:.2f}  sigma={sigma:.2f}")
    if best["lambda"] in (min(cfg["lambda_grid"]), max(cfg["lambda_grid"])):
        print("   NOTE: lambda is at the edge of the grid")

    later = sorted(s for s in per if s not in cfg["tune_seasons"])
    e0 = min(span[s][0] for s in later)
    e1 = max(span[s][1] for s in later)
    preds = wf.run(rows, lam=best["lambda"], halflife_days=best["halflife"], start=e0, end=e1,
                   min_games=cfg["min_games_before_predicting"], prep=prep)
    rec = []
    for p in preds:
        g = by_id[p.game_id]
        rec.append({"season": g.season, "y": g.home_won, "p_model": moneyline_probs(p.mu, sigma)[0],
                    "p_market": g.p_market, "p_base": p.p_base})
    print(f"\n== Out-of-sample comparison, parameters frozen ({len(rec)} games, {later})")
    print(f"   {'season':8} {'n':>5} | {'logloss model':>13} {'market':>8} {'home-rate':>9} | {'brier model':>11} {'market':>8} | model vs market gain (se, t)")
    report = {"sigma": sigma, "lambda": best["lambda"], "halflife": best["halflife"], "seasons": {}}
    for s in later + ["ALL"]:
        sub = [r for r in rec if s == "ALL" or r["season"] == s]
        if len(sub) < 30:
            continue
        y = np.array([r["y"] for r in sub])
        pm, pk, pb = (np.array([r[k] for r in sub]) for k in ("p_model", "p_market", "p_base"))
        gain = mk.paired_log_loss_gain(pm, pk, y)
        print(f"   {s:8} {len(sub):5d} | {mk.log_loss(pm, y):13.4f} {mk.log_loss(pk, y):8.4f} {mk.log_loss(pb, y):9.4f} |"
              f" {mk.brier(pm, y):11.4f} {mk.brier(pk, y):8.4f} | {gain['gain']:+.4f} ({gain['se']:.4f}, t={gain['t']:+.1f})")
        cal_m = wf.recalibration(pm, y)
        cal_k = wf.recalibration(pk, y)
        report["seasons"][s] = {"n": len(sub), "ll_model": mk.log_loss(pm, y), "ll_market": mk.log_loss(pk, y),
                                "ll_base": mk.log_loss(pb, y), "gain_vs_market": gain,
                                "slope_model": cal_m["slope"], "slope_market": cal_k["slope"]}
    print("   (gain > 0 would mean the model beats the market; negative means the market is better)")
    print("\n   Calibration slope (1.0 = perfect), 95% range:")
    for s in later + ["ALL"]:
        sub = [r for r in rec if s == "ALL" or r["season"] == s]
        if len(sub) < 30:
            continue
        y = np.array([r["y"] for r in sub])
        for name in ("p_model", "p_market"):
            c = wf.recalibration(np.array([r[name] for r in sub]), y)
            print(f"     {s:8} {name:9} slope {c['slope']:.2f} ({c['slope'] - 1.96 * c['slope_se']:.2f}..{c['slope'] + 1.96 * c['slope_se']:.2f})")

    print(f"\n== Does the model add anything to the market?  logit(win) ~ a + b*logit(model) + c*logit(market)")
    fit_rows = [r for r in rec if r["season"] in cfg["blend_fit_seasons"]]
    test_rows = [r for r in rec if r["season"] in cfg["test_seasons"]]
    if len(fit_rows) >= 200 and len(test_rows) >= 100:
        def xy(rs):
            return (np.column_stack([mk.logit([r["p_model"] for r in rs]), mk.logit([r["p_market"] for r in rs])]),
                    np.array([r["y"] for r in rs]))
        xf, yf = xy(fit_rows)
        xt, yt = xy(test_rows)
        fit = mk.logistic_fit(xf, yf)
        names = ["intercept", "model", "market"]
        print(f"   fitted on {cfg['blend_fit_seasons']} (n={len(yf)}):")
        for nme, c, se in zip(names, fit["coef"], fit["se"]):
            print(f"     {nme:9} {c:+.3f}  (se {se:.3f})")
        print("   market weight near 1 and model weight near 0 means the market already contains what the model knows.")
        p_blend = mk.predict_logistic(fit, xt)
        p_mkt = mk.inv_logit(xt[:, 1])
        g = mk.paired_log_loss_gain(p_blend, p_mkt, yt)
        print(f"   test on {cfg['test_seasons']} (n={len(yt)}): market logloss {mk.log_loss(p_mkt, yt):.4f}, "
              f"blend {mk.log_loss(p_blend, yt):.4f}; blend gain {g['gain']:+.4f} (se {g['se']:.4f}, t={g['t']:+.1f})")
        verdict = ("within noise: no evidence the model adds to the market" if abs(g["t"]) < 2 else
                   ("blend better by a statistically visible margin (still one season: confirm before trusting)" if g["gain"] > 0
                    else "blend WORSE than the market out of sample: the model adds nothing"))
        print("   verdict:", verdict)
        report["blend"] = {"fit": fit, "test_gain": g, "verdict": verdict}
    else:
        print("   not enough games in the configured blend/test seasons")

    out = ROOT / "data" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"market_eval_{dt.date.today()}.json"
    f.write_text(json.dumps(report, indent=2, default=float))
    print(f"\nreport written: {f}")


if __name__ == "__main__":
    main()
