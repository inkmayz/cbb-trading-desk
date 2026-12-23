import pandas as pd

import daily
import lineups


def box():
    rows = []
    for g in range(6):
        for team, star in ((1, 11), (2, 22)):
            for a in (star, star + 100):
                if a == 11 and g == 5:
                    continue  # team 1's star misses the last game
                rows.append(dict(game_id=g, game_date=f"2026-12-0{g + 1}", athlete_id=a,
                                 athlete_display_name=str(a), team_id=team, minutes=32,
                                 points=20 if a == star else 8, field_goals_made=0,
                                 field_goals_attempted=0, free_throws_made=0,
                                 free_throws_attempted=0, offensive_rebounds=0,
                                 defensive_rebounds=0, assists=0, steals=0, blocks=0,
                                 turnovers=0, fouls=0))
    return pd.DataFrame(rows)


def test_absences_move_the_margin_the_right_way():
    t = lineups.regulars(box())
    assert set(t.athlete_id[~t.played_last]) == {11}
    assert lineups.margin_change(t, 1, 2) < 0 < lineups.margin_change(t, 2, 1)
    star = lineups.margin_change(t, 1, 2, [], [22])
    assert star > lineups.margin_change(t, 1, 2, [], [122]) > lineups.margin_change(t, 1, 2, [], [])


def test_injury_check_matches_the_lineup_that_plays():
    t = lineups.regulars(box())
    assert t.missed[t.athlete_id == 11].item() == 1
    # Team 1's star is in doubt; betting on team 2 (away) needs that star out.
    note, fragile = daily.injury_check(t, 1, 2, {1: "One", 2: "Two"}, "away", 0.0, 0.0)
    (row, playing, out), = lineups.questions(t, 1, 2)
    assert row.athlete_id == 11 and playing > out
    assert note.startswith("11 (One, missed last 1)") and fragile
    assert playing == lineups.margin_change(t, 1, 2, [], [])
