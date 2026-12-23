import numpy as np
import pandas as pd

import cbb_model as m


def fake_games(days=30, seed=0):
    rng = np.random.default_rng(seed)
    rows = []
    for d in range(days):
        order = rng.permutation(20)
        for h, a in zip(order[:10], order[10:]):
            rows.append(dict(date=pd.Timestamp("2025-11-10") + pd.Timedelta(days=d),
                             team_id_h=h, team_id_a=a, neutral=False, pace=70.0,
                             eff_h=105 + (h - a) + rng.normal(0, 3),
                             eff_a=100 - (h - a) + rng.normal(0, 3)))
    return pd.DataFrame(rows)


def fit(games):
    return m.Ratings(m.starting_point(range(20))).add(games)


def test_recovers_team_order():
    r = fit(fake_games())
    net = r.x[:20] - r.x[20:40]
    assert np.corrcoef(net, np.arange(20))[0, 1] > 0.98


def test_neutral_court_removes_home_edge():
    r = fit(fake_games())
    ab = r.predict([3], [9], [True]).margin[0]
    ba = r.predict([9], [3], [True]).margin[0]
    assert abs(ab + ba) < 1e-9
    assert r.predict([3], [9], [False]).margin[0] > ab


def test_batch_matches_day_by_day():
    g = fake_games()
    cut = g.date.unique()[15]
    split = fit(g[g.date < cut]).add(g[g.date >= cut])
    assert np.allclose(split.x, fit(g).x)


def test_neutral_sites_lower_the_total_but_not_the_margin():
    import cbb_model
    r = cbb_model.Ratings({"mu": 100.0, "hca": 0.0, "pace": 70.0,
                           "teams": {1: [10.0, 0, 0], 2: [0.0, 0, 0]}})
    home, neutral = r.predict([1, 1], [2, 2], [False, True]).itertuples()
    assert abs(neutral.total - home.total - cbb_model.NEUTRAL_TOTAL) < 1e-9
    assert abs(neutral.margin - home.margin) < 1e-9
    assert abs(neutral.home_points + neutral.away_points - neutral.total) < 1e-9
