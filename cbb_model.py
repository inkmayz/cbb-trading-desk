"""Opponent-adjusted efficiency and pace ratings for college basketball.

Every rating is solved only from games played before the prediction date.
Data: ESPN box scores published by sportsdataverse on GitHub (no API key).
"""
import json
from math import erf, sqrt
from pathlib import Path

import numpy as np
import pandas as pd

RELEASES = ("https://github.com/sportsdataverse/sportsdataverse-data/releases/"
            "download/espn_mens_college_basketball_")
FILES = {"box": "team_boxscores/team_box", "schedule": "schedules/mbb_schedule",
         "players": "player_boxscores/player_box", "pbp": "pbp/play_by_play"}
PRIORS_FILE = Path(__file__).with_name("priors.json")

# Tuned on 2021-22 through 2024-25 only.
NET_PRIOR = 5.0       # games of weight on preseason team strength
SCORING_PRIOR = 12.0  # games of weight on preseason scoring environment
PACE_PRIOR = 3.0
CARRY_NET, CARRY_SCORING, CARRY_PACE = 0.95, 0.60, 0.70
HALF_LIFE_DAYS = 250.0
THREE_POINT_LUCK = 0.5  # share of the 3P% gap vs. average treated as luck

# Standard deviation of (actual - predicted) in walk-forward testing.
MARGIN_SD, TOTAL_SD = 11.5, 17.0
# Share of the gap between model and line that has held up against closing
# lines (2017-18 onward). The rest is the market knowing something we do not.
SPREAD_TRUST, TOTAL_TRUST = 0.25, 0.10
# Neutral-site totals finished about a point under the model in 2017-18
# through 2024-25. Taken evenly from both teams, so margins do not move.
NEUTRAL_TOTAL = -1.0
BREAK_EVEN = 110 / 210  # at -110


def win_probability(gap, trust, sd):
    """Chance a bet wins when the model is `gap` points on its side of the line."""
    return 0.5 * (1 + erf(trust * gap / (sd * sqrt(2))))


def read(kind, season, folder=None, columns=None):
    """Read a season file, from `folder` if given (downloading once), else the web."""
    url = f"{RELEASES}{FILES[kind]}_{season}.parquet"
    if folder is None:
        return pd.read_parquet(url, columns=columns)
    path = Path(folder) / url.rsplit("/", 1)[1]
    if not path.exists():
        from urllib.request import urlretrieve
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        urlretrieve(url, part)
        part.rename(path)
    return pd.read_parquet(path, columns=columns)


def load_season(season, folder=None):
    """Return (completed D1-vs-D1 games, full schedule)."""
    stats = ["team_score", "field_goals_attempted", "free_throws_attempted",
             "offensive_rebounds", "total_turnovers",
             "three_point_field_goals_attempted", "three_point_field_goals_made"]
    box = read("box", season, folder).drop_duplicates(["game_id", "team_id"])
    sched = read("schedule", season, folder).drop_duplicates("game_id")
    box[stats] = box[stats].apply(pd.to_numeric, errors="coerce")
    keep = ["game_id", "team_id", "team_location"] + stats
    games = (box.loc[box.team_home_away == "home", keep + ["game_date"]]
             .merge(box.loc[box.team_home_away == "away", keep],
                    on="game_id", suffixes=("_h", "_a"))
             .merge(sched[["game_id", "neutral_site", "status_period",
                           "status_type_completed"]], on="game_id"))
    games = games[games.status_type_completed.fillna(False).astype(bool)
                  & (games.team_score_h + games.team_score_a > 60)]

    # Non-D1 opponents show up in only a handful of games.
    count = pd.concat([games.team_id_h, games.team_id_a]).value_counts()
    d1 = set(count.index[count >= 0.45 * count.max()])
    games = games[games.team_id_h.isin(d1) & games.team_id_a.isin(d1)].copy()

    def possessions(s):
        return (games[f"field_goals_attempted_{s}"] - games[f"offensive_rebounds_{s}"]
                + games[f"total_turnovers_{s}"] + 0.475 * games[f"free_throws_attempted_{s}"])

    def efficiency(s):
        luck = 3 * 0.65 * (games[f"three_point_field_goals_made_{s}"]
                           - 0.34 * games[f"three_point_field_goals_attempted_{s}"])
        return 100 * (games[f"team_score_{s}"]
                      - THREE_POINT_LUCK * luck.fillna(0)) / games.poss

    games["poss"] = (possessions("h") + possessions("a")) / 2
    overtimes = pd.to_numeric(games.status_period, errors="coerce").fillna(2).clip(2, 8) - 2
    games["pace"] = games.poss * 40 / (40 + 5 * overtimes)
    games = games[games.pace.between(50, 100)].copy()
    games["eff_h"], games["eff_a"] = efficiency("h"), efficiency("a")
    games["neutral"] = games.neutral_site.fillna(False).astype(bool)
    games["margin"] = games.team_score_h - games.team_score_a
    games["total"] = games.team_score_h + games.team_score_a
    games["date"] = pd.to_datetime(games.game_date)
    games["season"] = season
    return games.sort_values(["date", "game_id"]).reset_index(drop=True), sched


def starting_point(teams, last=None, roster_net=None):
    """Preseason values: last season regressed, net strength from roster if known."""
    last, roster_net = last or {}, roster_net or {}
    prev = last.get("teams", {})
    start = {"mu": last.get("mu", 103.0), "hca": last.get("hca", 1.6),
             "pace": last.get("pace", 69.0), "teams": {}}
    for t in teams:
        if t in prev:
            net, scoring, pace = (np.array(prev[t])
                                  * [CARRY_NET, CARRY_SCORING, CARRY_PACE])
        else:
            net, scoring, pace = (-8.0 if prev else 0.0), 0.0, 0.0
        start["teams"][t] = [float(roster_net.get(t, net)), float(scoring), float(pace)]
    return start


class Ratings:
    """Ridge regression on game efficiency and pace, updated day by day."""

    def __init__(self, start):
        self.ids = list(start["teams"])
        self.ix = {t: i for i, t in enumerate(self.ids)}
        n = self.n = len(self.ids)
        v = np.array([start["teams"][t] for t in self.ids], float).reshape(n, 3)
        # Parameters: offense[n], points allowed[n], average efficiency, home edge.
        self.m = np.r_[(v[:, 0] + v[:, 1]) / 2, (v[:, 1] - v[:, 0]) / 2,
                       start["mu"], start["hca"]]
        self.mp = np.r_[v[:, 2], start["pace"]]
        i = np.arange(n)
        self.L = np.diag(np.r_[np.full(2 * n, (NET_PRIOR + SCORING_PRIOR) / 2), 2.5, 200.0])
        self.L[i, n + i] = self.L[n + i, i] = (SCORING_PRIOR - NET_PRIOR) / 2
        self.Lp = np.diag(np.r_[np.full(n, PACE_PRIOR), 2.5])
        self.A, self.b = np.zeros_like(self.L), np.zeros(2 * n + 2)
        self.Ap, self.bp = np.zeros_like(self.Lp), np.zeros(n + 1)
        self.games = np.zeros(n, int)
        self.day = None
        self.solve()

    def solve(self):
        self.x = self.m + np.linalg.solve(self.A + self.L, self.b - self.A @ self.m)
        self.xp = self.mp + np.linalg.solve(self.Ap + self.Lp, self.bp - self.Ap @ self.mp)

    def add_day(self, g):
        """Add all games from one date, then re-solve."""
        day = g.date.iloc[0]
        if self.day is not None:
            f = 0.5 ** ((day - self.day).days / HALF_LIFE_DAYS)
            for M in (self.A, self.b, self.Ap, self.bp):
                M *= f
        self.day = day
        n, k, r = self.n, len(g), np.arange(len(g))
        h, a = g.team_id_h.map(self.ix).values, g.team_id_a.map(self.ix).values
        site = np.where(g.neutral, 0.0, 1.0)
        for off, dfn, sign, y in ((h, a, 1, g.eff_h), (a, h, -1, g.eff_a)):
            X = np.zeros((k, 2 * n + 2))
            X[r, off] = X[r, n + dfn] = X[:, 2 * n] = 1
            X[:, 2 * n + 1] = sign * site
            self.A += X.T @ X
            self.b += X.T @ y.values
        X = np.zeros((k, n + 1))
        X[r, h] = X[r, a] = X[:, n] = 1
        self.Ap += X.T @ X
        self.bp += X.T @ g.pace.values
        np.add.at(self.games, h, 1)
        np.add.at(self.games, a, 1)
        self.solve()

    def add(self, games):
        for _, g in games.groupby("date"):
            self.add_day(g)
        return self

    def predict(self, home, away, neutral):
        """Arrays of team ids in, projected points out."""
        n, x = self.n, self.x
        h = np.array([self.ix[t] for t in home], int)
        a = np.array([self.ix[t] for t in away], int)
        neutral = np.asarray(neutral, bool)
        edge = np.where(neutral, 0.0, x[2 * n + 1])
        shift = np.where(neutral, NEUTRAL_TOTAL / 2, 0.0)
        pace = self.xp[n] + self.xp[h] + self.xp[a]
        hp = (x[2 * n] + x[h] + x[n + a] + edge) * pace / 100 + shift
        ap = (x[2 * n] + x[a] + x[n + h] - edge) * pace / 100 + shift
        return pd.DataFrame({"home_points": hp, "away_points": ap, "pace": pace,
                             "margin": hp - ap, "total": hp + ap,
                             "home_games": self.games[h], "away_games": self.games[a]})

    def state(self):
        n, x = self.n, self.x
        return {"mu": float(x[2 * n]), "hca": float(x[2 * n + 1]), "pace": float(self.xp[n]),
                "teams": {t: [float(x[i] - x[n + i]), float(x[i] + x[n + i]), float(self.xp[i])]
                          for t, i in self.ix.items()}}


def current_season():
    return int(json.loads(PRIORS_FILE.read_text())["season"])


def current(folder=None, before=None):
    """Load the season in priors.json. Returns (ratings, team table, schedule).

    With `before`, only games on earlier dates are used.
    """
    saved = json.loads(PRIORS_FILE.read_text())
    games, sched = load_season(saved["season"], folder)
    teams = pd.concat([games[["team_id_h", "team_location_h"]].set_axis(["id", "team"], axis=1),
                       games[["team_id_a", "team_location_a"]].set_axis(["id", "team"], axis=1)]
                      ).drop_duplicates("id")
    start = {**saved["start"], "teams": {int(t): v for t, v in saved["start"]["teams"].items()}}
    start["teams"] = {int(t): start["teams"].get(int(t), [-8.0, 0.0, 0.0]) for t in teams.id}
    if before is not None:
        games = games[games.date < pd.Timestamp(before)]
    r = Ratings(start).add(games)
    n = r.n
    i = teams.id.map(r.ix).values
    table = pd.DataFrame({"id": teams.id.values, "team": teams.team.values,
                          "offense": r.x[2 * n] + r.x[i], "defense": r.x[2 * n] + r.x[n + i],
                          "net": r.x[i] - r.x[n + i], "pace": r.xp[n] + r.xp[i],
                          "games": r.games[i]})
    table = table.sort_values("net", ascending=False, ignore_index=True)
    table.insert(0, "rank", table.index + 1)
    return r, table, sched


def upcoming(r, sched, days=2, today=None):
    """Projections for games not yet played, from `today` (US Eastern) onward."""
    s = sched[~sched.status_type_completed.fillna(False).astype(bool)].copy()
    s["date"] = pd.to_datetime(s.game_date)
    today = pd.Timestamp(today) if today else pd.Timestamp.now("America/New_York").tz_localize(None)
    today = today.normalize()
    s = s[s.date.between(today, today + pd.Timedelta(days=days - 1))]
    s["home_id"], s["away_id"] = s.home_id.astype(int), s.away_id.astype(int)
    s = s[s.home_id.isin(r.ix) & s.away_id.isin(r.ix)].sort_values("game_date_time")
    p = r.predict(s.home_id, s.away_id, s.neutral_site.fillna(False))
    info = pd.DataFrame({"date": s.date.dt.date, "away": s.away_location,
                         "home": s.home_location,
                         "neutral": s.neutral_site.fillna(False).astype(bool)})
    return pd.concat([info.reset_index(drop=True), p], axis=1)
