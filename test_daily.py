import pandas as pd

import cbb_model
import daily

NOW = pd.Timestamp("2026-12-23T12:00Z")


def pick(side, market, line):
    return dict(game_id=1, market=market, side=side, line=line, book="A", start="x")


def settle(side, market, line, close, home, away):
    log = pd.DataFrame([pick(side, market, line)]).reindex(columns=daily.COLUMNS)
    field = daily.MARKETS[market][0]
    games = [{"id": 1, "status": "final", "homePoints": home, "awayPoints": away}]
    r = daily.grade(log, games, [{"gameId": 1, "lines": [{"provider": "A", field: close}]}]).iloc[0]
    return r.result, r.clv


def test_grading_all_sides():
    # Home -3 closes -5 and wins by 4: covers, beat the close by 2.
    assert settle("home", "spread", -3.0, -5.0, 74, 70) == ("win", 2)
    # Away +3 closes home -5 (away +5): loses by 4, worse than close by 2.
    assert settle("away", "spread", -3.0, -5.0, 74, 70) == ("loss", -2)
    assert settle("over", "total", 140.0, 143.0, 74, 70) == ("win", 3)
    assert settle("under", "total", 140.0, 143.0, 74, 70) == ("loss", -3)
    assert settle("home", "spread", -4.0, -4.0, 74, 70) == ("push", 0)


def test_bad_quotes_are_dropped():
    flipped = {"provider": "A", "spread": 24.5, "homeMoneyline": -5000, "awayMoneyline": 1800}
    good = {"provider": "B", "spread": -24.5, "homeMoneyline": -5000, "awayMoneyline": 1800}
    assert daily.book_lines([flipped, good], "spread") == {"B": -24.5}
    no_ml = {"provider": "C", "spread": 24.5}
    assert daily.book_lines([good, no_ml], "spread") == {}


def test_picks_logged_once_and_only_above_gap():
    b = pd.DataFrame([{**pick("home", "spread", -3.0), "gap": 2.5, "start": NOW},
                      {**pick("over", "total", 140.0), "gap": 1.0, "start": NOW}])
    log = daily.add_picks(pd.DataFrame(columns=daily.COLUMNS), b, NOW)
    assert list(log.market) == ["spread"]
    assert len(daily.add_picks(log, b, NOW)) == 1


def test_swapped_neutral_game_stays_on_the_right_team(monkeypatch):
    import cbb_model
    monkeypatch.setattr(daily, "TEAM_IDS", {1: 10, 2: 20})
    start = cbb_model.starting_point([10, 20], roster_net={10: 20.0, 20: 0.0})
    sched = pd.DataFrame([dict(game_id=9, home_id=20, away_id=10, neutral_site=True)])
    game = dict(id=5, sourceId="9", status="scheduled", startDate="2026-12-23T20:00Z",
                homeTeamId=1, awayTeamId=2, homeTeam="Strong", awayTeam="Weak")
    lines = [{"gameId": 5, "lines": [{"provider": "A", "spread": -1.5}]}]
    b = daily.board([game], lines, cbb_model.Ratings(start), sched, NOW)
    assert b.pick[0] == "Strong -1.5" and b.model[0] < -10


def test_key_paste_mistakes_are_cleaned():
    for key in ("abc123", "abc123\n", " abc123 ", '"abc123"', "Bearer abc123\n", "abc\n123"):
        assert daily.clean_key(key) == "abc123"


def test_win_estimate_is_shrunk_toward_the_line():
    from cbb_model import MARGIN_SD, SPREAD_TRUST, win_probability
    assert win_probability(0, SPREAD_TRUST, MARGIN_SD) == 0.5
    assert 0.52 < win_probability(3, SPREAD_TRUST, MARGIN_SD) < 0.53
    assert win_probability(-3, SPREAD_TRUST, MARGIN_SD) < 0.5


def test_first_half_and_team_total_numbers():
    base = dict(game_id=1, start=NOW, away="Away", home="Home", gap=0)
    b = pd.DataFrame([{**base, "market": "spread", "market_line": -10.0, "model": -14.0},
                      {**base, "market": "total", "market_line": 150.0, "model": 150.0}])
    d = daily.half_and_team_totals(b).set_index("bet")
    half = d.loc["1st half"]
    # Market 1H -5.7, model -8.0, estimate -6.3; needs about half a point to spare.
    assert half.fair == -6.3 and half.need == "Home -5.5 or better" and half.lean
    # Home implied 80, model 82; away implied 70, model 68.
    assert set(d.loc["Team total"].need) == {"Home over 79.5 or lower", "Away under 70.5 or higher"}
    dearer = daily.half_and_team_totals(b, -120).set_index("bet").loc["1st half"]
    assert dearer.need == "Home -5.0 or better"


def test_past_picks_are_graded_by_team_and_line():
    start = {"mu": 100.0, "hca": 3.0, "pace": 68.0, "teams": {11: [20.0, 0, 0], 22: [-20.0, 0, 0]}}
    sched = pd.DataFrame([{"game_id": 9, "home_id": 11, "away_id": 22, "neutral_site": False}])
    ids, daily.TEAM_IDS = daily.TEAM_IDS, {1: 11, 2: 22}
    try:
        game = dict(id=5, sourceId="9", startDate=NOW.isoformat(), status="final", homeTeamId=1,
                    awayTeamId=2, homeTeam="Strong", awayTeam="Weak", homePoints=80, awayPoints=70)
        lines = [{"gameId": 5, "lines": [{"provider": "A", "spread": -10.5, "spreadOpen": -9.5,
                                          "overUnder": None, "overUnderOpen": None}]}]
        args = [game], lines, cbb_model.Ratings(start), sched, NOW
        close, opening = daily.score_board(*args), daily.score_board(*args, opening=True)
        unplayed = daily.score_board([{**game, "status": "scheduled"}], *args[1:])
    finally:
        daily.TEAM_IDS = ids
    assert (close.pick[0], close.result[0]) == ("Strong -10.5", "loss")
    assert (opening.pick[0], opening.result[0]) == ("Strong -9.5", "win")
    assert unplayed.empty
    s = daily.past_summary(close).set_index("picks")
    assert s.loc["spreads, gap 2+", "record"] == "0-1-0" and s.loc["spreads, gap 2+", "units"] == -1.1
