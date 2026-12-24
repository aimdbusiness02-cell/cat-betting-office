import numpy as np
import pytest

from office.model import market as mk
from office.sports.nba import market_csv

HEADER = "date_utc,week,home_team,away_team,home_no_vig_close_prob,home_won,home_score,away_score,n_books,season,home_rest,away_rest\n"


def test_logistic_fit_recovers_known_weights():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(20000, 2))
    y = (rng.random(20000) < mk.inv_logit(0.2 + 1.0 * x[:, 0] + 0.0 * x[:, 1])).astype(float)
    f = mk.logistic_fit(x, y)
    assert abs(f["coef"][1] - 1.0) < 4 * f["se"][1]
    assert abs(f["coef"][2]) < 4 * f["se"][2]


def test_truth_beats_noisy_version_and_gain_sign():
    rng = np.random.default_rng(2)
    z = rng.normal(size=20000)
    p_true = mk.inv_logit(z)
    y = (rng.random(20000) < p_true).astype(float)
    p_noisy = mk.inv_logit(z + rng.normal(scale=0.7, size=20000))
    g = mk.paired_log_loss_gain(p_true, p_noisy, y)        # truth should be better
    assert g["gain"] > 0 and g["t"] > 5
    assert mk.paired_log_loss_gain(p_noisy, p_true, y)["gain"] < 0


def test_identical_predictions_have_zero_gain():
    p = np.array([0.3, 0.6, 0.8, 0.5] * 50)
    y = np.array([0, 1, 1, 0] * 50)
    assert mk.paired_log_loss_gain(p, p, y)["gain"] == 0.0


def test_log_loss_known_value():
    assert mk.log_loss([0.5, 0.5], [1, 0]) == pytest.approx(np.log(2))


def _write(tmp_path, body):
    f = tmp_path / "m.csv"
    f.write_text(HEADER + body)
    return f


def test_loader_keeps_good_rows_and_drops_bad(tmp_path):
    f = _write(tmp_path,
               "2021-10-19,1,A,B,0.55,1,100,90,15,2021-22,,\n"
               "2021-10-19,1,C,D,0.55,0,100,90,15,2021-22,,\n"      # home_won disagrees with score
               "2021-10-20,1,E,F,1.2,1,100,90,15,2021-22,,\n"       # probability out of range
               "2021-10-20,1,G,H,0.5,1,100,100,15,2021-22,,\n"      # tie
               "2021-10-19,1,A,B,0.55,1,100,90,15,2021-22,,\n"      # duplicate
               "2021-10-21,1,I,J,0.4,0,90,100,12,2021-22,,\n")
    games, problems = market_csv.load(f)
    assert [g.game_id for g in games] == ["2021-10-19|A|B", "2021-10-21|I|J"]
    assert len(problems) == 4
    assert games[0].margin == 10.0 and games[1].home_won == 0


def test_loader_rejects_missing_columns(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        market_csv.load(f)
