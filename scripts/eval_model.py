"""Walk-forward test of the strength model on the real games in the database (read-only).

    python scripts/eval_model.py

1. Tunes lambda and halflife on the TUNING seasons only (config/model.yaml), by out-of-sample margin RMSE.
2. Takes sigma from the out-of-sample errors of the best tuning run.
3. Freezes all three and evaluates on the later seasons. Nothing is tuned on them.
Writes data/reports/model_eval_<date>.json (git-ignored).
"""
import datetime as dt
import json
import pathlib
import sys
import time

from office.core.config import load_env
from office.core.db import connect

load_env()
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from office.core.config import ROOT  # noqa: E402
from office.model import walkforward as wf  # noqa: E402
from office.model.strength import GameRow, prepare  # noqa: E402
import yaml  # noqa: E402


def load_games():
    with connect() as c:
        rows = c.execute(
            "select game_id, season, game_date_et, home_team_id, away_team_id, coalesce(neutral_site,false),"
            " home_score, away_score from games where status='final' and game_id like '002%'"
            " and home_score is not null and away_score is not null and game_date_et is not null"
            " order by game_date_et, game_id").fetchall()
    games = [GameRow(r[0], r[2], r[3], r[4], bool(r[5]), float(r[6] - r[7])) for r in rows]
    seasons = {r[0]: r[1] for r in rows}
    return games, seasons


def main():
    cfg = yaml.safe_load(open(ROOT / "config" / "model.yaml"))["tuning"]
    games, season_of = load_games()
    print(f"games loaded: {len(games)}  seasons: {sorted(set(season_of.values()))}")
    prep = prepare(games)
    tune_seasons = set(cfg["seasons"])
    tune_dates = [g.date for g in games if season_of[g.game_id] in tune_seasons]
    t0, t1 = min(tune_dates), max(tune_dates)
    min_games = cfg["min_games_before_predicting"]
    print(f"\n== Tuning on {sorted(tune_seasons)}  ({t0} .. {t1}), min games before predicting {min_games}")
    table, best = [], None
    started = time.time()
    for lam in cfg["lambda_grid"]:
        for hl in cfg["halflife_days_grid"]:
            preds = wf.run(games, lam=lam, halflife_days=hl, start=t0, end=t1, min_games=min_games, prep=prep)
            r = wf.rmse(preds)
            table.append({"lambda": lam, "halflife_days": hl, "n": len(preds), "rmse": r})
            if best is None or r < best["rmse"]:
                best = {"lambda": lam, "halflife_days": hl, "n": len(preds), "rmse": r, "preds": preds}
    print(f"   {len(table)} combinations in {time.time() - started:.0f} s")
    for row in sorted(table, key=lambda x: x["rmse"])[:8]:
        print(f"   lambda={row['lambda']:<5} halflife={row['halflife_days']:<7} n={row['n']}  rmse={row['rmse']:.3f}")
    print(f"   worst: rmse={max(t['rmse'] for t in table):.3f}")
    sigma_rmse = best["rmse"]
    rs = wf.residual_summary(best["preds"])
    sigma = wf.best_sigma_for_win_probability(best["preds"])      # chosen on the tuning seasons only
    print(f"\nChosen (by out-of-sample RMSE): lambda={best['lambda']} halflife={best['halflife_days']}  (n={best['n']})")
    print(f"   noise scale by RMSE = {sigma_rmse:.2f} points | by win-probability log loss = {sigma:.2f} points")
    print(f"   residuals: sd {rs['sd']:.2f}, robust sd (IQR/1.349) {rs['robust_sd_from_iqr']:.2f}, "
          f"excess kurtosis {rs['excess_kurtosis']:+.2f} (0 = normal)")
    print(f"   sigma used for probabilities from here on: {sigma:.2f}  (frozen)")
    edge = best["lambda"] in (min(cfg["lambda_grid"]), max(cfg["lambda_grid"])) or \
        best["halflife_days"] in (min(cfg["halflife_days_grid"]), max(cfg["halflife_days_grid"]))
    if edge:
        print("   NOTE: the best value sits at the edge of the search grid; the grid may need widening.")
    tune_m = wf.metrics(best["preds"], sigma)

    report = {"tuning": {"table": table, "chosen": {k: best[k] for k in ("lambda", "halflife_days", "n", "rmse")},
                         "sigma_rmse": sigma_rmse, "sigma": sigma, "residuals": rs, "metrics": tune_m}, "evaluation": {}}
    eval_seasons = sorted(set(season_of.values()) - tune_seasons)
    print(f"\n== Evaluation, parameters frozen. Seasons: {eval_seasons}")
    eval_preds = {}
    for label, wanted in [("all evaluation seasons", set(eval_seasons))] + [(s_, {s_}) for s_ in eval_seasons]:
        ds = [g.date for g in games if season_of[g.game_id] in wanted]
        if not ds:
            continue
        preds = wf.run(games, lam=best["lambda"], halflife_days=best["halflife_days"], start=min(ds), end=max(ds),
                       min_games=min_games, prep=prep)
        preds = [p for p in preds if season_of[p.game_id] in wanted]
        eval_preds[label] = preds
        try:
            m = wf.metrics(preds, sigma)
        except ValueError as e:
            print(f"\n{label}: {e}")
            continue
        report["evaluation"][label] = m
        rc = m["recalibration"]
        print(f"\n{label}: n={m['n']}")
        print(f"   margin RMSE {m['rmse']:.2f} vs {m['rmse_baseline']:.2f} for 'no team information' | MAE {m['mae']:.2f} | bias {m['bias_points']:+.2f} pts")
        print(f"   home-win accuracy {m['accuracy']:.3f}  log loss {m['log_loss']:.4f}  baseline {m['log_loss_baseline']:.4f}"
              f"  gain {m['log_loss_gain_vs_baseline']:+.4f}  | Brier {m['brier']:.4f} vs {m['brier_baseline']:.4f}")
        print(f"   recalibration slope {rc['slope']:.2f} (95% range {rc['slope'] - 1.96 * rc['slope_se']:.2f} to {rc['slope'] + 1.96 * rc['slope_se']:.2f})  intercept {rc['intercept']:+.2f}")
    allp = eval_preds.get("all evaluation seasons")
    if allp:
        print(f"\n== Spread-style calibration (no bookmaker lines needed), sigma {sigma:.2f}, n={len(allp)}")
        print("   a line d points away from the model's expectation: model P(margin - mu > d) vs what happened")
        oc = wf.offset_calibration(allp, sigma)
        report["evaluation"]["offset_calibration"] = oc
        for r in oc:
            print(f"   d={r['offset']:+5.1f}  model {r['model_p']:.3f}  observed {r['observed']:.3f} +/- {1.96 * r['se']:.3f}")
        m2 = wf.metrics(allp, sigma_rmse)
        print(f"   (for comparison, with sigma = RMSE {sigma_rmse:.2f}: log loss {m2['log_loss']:.4f}, slope {m2['recalibration']['slope']:.2f})")

    # Placebo: shuffle the results among games within each season (20 different shuffles).
    # With scrambled results the model must show NO skill. Real skill has to stand far above this noise.
    import random
    import statistics
    by_season: dict[str, list[int]] = {}
    for i, g in enumerate(games):
        by_season.setdefault(season_of[g.game_id], []).append(i)
    ds = [g.date for g in games if season_of[g.game_id] in set(eval_seasons)]
    gains, slopes = [], []
    for seed in range(20):
        rng = random.Random(seed)
        shuffled = list(games)
        for idxs in by_season.values():
            vals = [games[i].margin for i in idxs]
            rng.shuffle(vals)
            for i, v in zip(idxs, vals):
                shuffled[i] = GameRow(games[i].game_id, games[i].date, games[i].home_id, games[i].away_id,
                                      games[i].neutral, v)
        pp = wf.run(shuffled, lam=best["lambda"], halflife_days=best["halflife_days"], start=min(ds), end=max(ds),
                    min_games=min_games)
        pm = wf.metrics(pp, sigma)
        gains.append(pm["log_loss_gain_vs_baseline"])
        slopes.append(pm["recalibration"]["slope"])
    real_gain = report["evaluation"].get("all evaluation seasons", {}).get("log_loss_gain_vs_baseline", float("nan"))
    print(f"\n== Placebo: results shuffled between games, 20 shuffles, same dates and teams (n={pm['n']} each)")
    print(f"   log loss gain vs baseline: mean {statistics.mean(gains):+.4f}  sd {statistics.pstdev(gains):.4f}  "
          f"max {max(gains):+.4f}   | REAL result: {real_gain:+.4f}")
    print(f"   recalibration slope: mean {statistics.mean(slopes):+.2f}  sd {statistics.pstdev(slopes):.2f} (noisy; for information)")
    report["placebo"] = {"gains": gains, "slopes": slopes}
    if statistics.mean(gains) > 0.005 or max(gains) > 0.02:
        print("   WARNING: the placebo shows skill. Something leaks. Do NOT trust the results above.")
    else:
        print(f"   OK: scrambled results give no skill; the real gain is {real_gain / max(max(gains), 1e-4):.0f}x the best placebo.")
    out = ROOT / "data" / "reports"
    out.mkdir(parents=True, exist_ok=True)
    f = out / f"model_eval_{dt.date.today():%Y%m%d}.json"
    f.write_text(json.dumps(report, indent=1, default=str))
    print(f"\nsaved {f}")


if __name__ == "__main__":
    main()
