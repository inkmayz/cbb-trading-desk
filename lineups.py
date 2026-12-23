"""Adjust projected margins for regulars who are out (or back).

The ratings already reflect how often each player has been available, so only
the difference from that counts: a player who has missed half the season is
half priced in. Fitted on 2017-18 through 2024-25; checked on later seasons.
"""
import json

import pandas as pd

import cbb_model

MIN_MINUTES, MIN_GAMES, MIN_TEAM_GAMES = 20, 3, 4
LAST_GAME_WEIGHT = 0.22  # assuming the last game's lineup plays again
CONFIRMED_WEIGHT = 0.28  # when tonight's absences are known


def regulars(players):
    """Season-to-date regulars, one row per player, from player box scores."""
    stats = ["minutes", "points", "field_goals_made", "field_goals_attempted",
             "free_throws_made", "free_throws_attempted", "offensive_rebounds",
             "defensive_rebounds", "assists", "steals", "blocks", "turnovers", "fouls"]
    p = players.copy()
    p[stats] = p[stats].apply(pd.to_numeric, errors="coerce").fillna(0)
    p = p[(p.minutes > 0) & p.athlete_id.notna()].drop_duplicates(["game_id", "athlete_id"])
    p["score"] = (p.points + .4 * p.field_goals_made - .7 * p.field_goals_attempted
                  - .4 * (p.free_throws_attempted - p.free_throws_made)
                  + .7 * p.offensive_rebounds + .3 * p.defensive_rebounds + p.steals
                  + .7 * p.assists + .7 * p.blocks - .4 * p.fouls - p.turnovers)
    team_games = p.groupby("team_id").game_id.nunique()
    last = (p[["team_id", "game_id", "game_date"]].drop_duplicates()
            .sort_values(["game_date", "game_id"]).groupby("team_id").game_id.last())
    p["in_last"] = p.game_id == p.team_id.map(last)
    t = p.groupby(["team_id", "athlete_id"]).agg(
        player=("athlete_display_name", "last"), games=("game_id", "size"),
        minutes=("minutes", "sum"), score=("score", "sum"),
        played_last=("in_last", "any")).reset_index()
    t["mpg"] = t.minutes / t.games
    t["available"] = t.games / t.team_id.map(team_games)
    per40 = (t.score + 27.5) / (t.minutes + 100) * 40  # pulled toward 11, the average
    t["value"] = t.mpg / 40 * (per40 - 5)
    t = t[(t.mpg >= MIN_MINUTES) & (t.games >= MIN_GAMES)
          & (t.team_id.map(team_games) >= MIN_TEAM_GAMES)]
    return t.sort_values(["team_id", "mpg"], ascending=[True, False], ignore_index=True)


def current(folder=None):
    season = int(json.loads(cbb_model.PRIORS_FILE.read_text())["season"])
    return regulars(cbb_model.read("players", season, folder))


def missing(table, team, out=None):
    """Value missing versus the season so far. `out`: player ids; None = last game's."""
    t = table[table.team_id == team]
    plays = t.played_last if out is None else ~t.athlete_id.isin(out)
    return float(((t.available - plays) * t.value).sum())


def margin_change(table, home, away, home_out=None, away_out=None):
    """Points to add to the home margin."""
    known = home_out is not None or away_out is not None
    weight = CONFIRMED_WEIGHT if known else LAST_GAME_WEIGHT
    return weight * (missing(table, away, away_out) - missing(table, home, home_out))
