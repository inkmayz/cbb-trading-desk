"""Daily screen: compare the model to current lines and keep a paper-bet log.

    CBBD_API_KEY=... python daily.py    # updates picks.csv (2 API calls)

A pick is logged once, at the first line seen with a big enough gap, and
graded against that book's closing line and the final score.
"""
import json
import os
from pathlib import Path

from statistics import NormalDist

import numpy as np
import pandas as pd
import requests

import cbb_model
import lineups

API = "https://api.collegebasketballdata.com"
LOG = Path(__file__).with_name("picks.csv")
# API team id -> ESPN team id, from the API's /teams endpoint.
TEAM_IDS = {int(k): v for k, v in
            json.loads(Path(__file__).with_name("team_ids.json").read_text()).items()}
MIN_GAP = 2.0
MAX_BOOK_SPREAD = 3.0  # books further apart than this: treat the line as bad
# First-half share of the full-game margin, and spread of results around the
# derived numbers, 2019-20 through 2024-25. Trust as in cbb_model.
HALF_SHARE, HALF_SD, HALF_TRUST = 0.57, 9.05, 0.25
TEAM_TOTAL_SD, TEAM_TOTAL_TRUST = 10.3, 0.10
HALF_LEAN, TEAM_TOTAL_LEAN = 1.0, 2.0  # disagreements worth looking up
MARKETS = {"spread": ("spread", "margin"), "total": ("overUnder", "total")}
COLUMNS = ["game_id", "start", "away", "home", "market", "pick", "side", "line", "book",
           "model", "gap", "logged_at", "close", "clv", "away_score", "home_score", "result", "lineup"]


def clean_key(key):
    """Undo common paste mistakes: line breaks, spaces, quotes, a Bearer prefix."""
    key = "".join(key.split()).strip("\"'")
    key = key.removeprefix("Bearer")
    if not key:
        raise ValueError("CBBD_API_KEY is empty.")
    return key


def fetch(path, key, start, end):
    r = requests.get(f"{API}/{path}", headers={"Authorization": f"Bearer {clean_key(key)}"}, timeout=60,
                     params={"startDateRange": f"{start:%Y-%m-%dT%H:%M:%SZ}",
                             "endDateRange": f"{end:%Y-%m-%dT%H:%M:%SZ}"})
    r.raise_for_status()
    if len(r.json()) >= 3000:
        raise RuntimeError("Hit the API's 3,000-game limit; use a shorter date range.")
    return r.json()


def book_lines(game_lines, market):
    """{book: number} for a game, or {} if the quotes look wrong."""
    field = MARKETS[market][0]
    out = {}
    for q in game_lines:
        x = q.get(field)
        if x is None or (market == "total" and not 100 <= x <= 200):
            continue
        h, a = q.get("homeMoneyline"), q.get("awayMoneyline")
        if market == "spread" and abs(x) >= 3 and h is not None and a is not None:
            if (h < a) != (x < 0):  # spread and moneyline favor different teams
                continue
        out[q["provider"]] = float(x)
    if out and max(out.values()) - min(out.values()) > MAX_BOOK_SPREAD:
        return {}
    return out


def injury_check(players, home, away, names, side, mid, fair):
    """What to look up before trusting a spread pick, and whether it matters.

    `fair` is the model's home spread before any lineup change. The edge is in
    points for the picked side; negative means the model would pick the other.
    """
    sign = 1 if side == "home" else -1
    notes, fragile = [], False
    for r, playing, out in lineups.questions(players, home, away):
        edges = [sign * (mid - (fair - change)) for change in (playing, out)]
        fragile |= min(edges) < MIN_GAP
        notes.append(f"{r.player} ({names[r.team_id]}, missed last {r.missed}): "
                     f"edge {edges[0]:+.1f} if playing, {edges[1]:+.1f} if out")
    return "; ".join(notes), fragile


def board(games, lines, ratings, sched, now, players=None):
    """One row per game and market for games that have not started.

    `lineup` is the change to the home spread for regulars out in the last game.
    `check` lists players to look up; `fragile` marks edges that depend on them.
    """
    quotes = {g["gameId"]: g["lines"] or [] for g in lines}
    espn = sched.drop_duplicates("game_id").set_index("game_id")
    rows = []
    for g in games:
        start = pd.Timestamp(g["startDate"])
        eid = int(g["sourceId"]) if str(g.get("sourceId") or "").isdigit() else None
        if g["status"] != "scheduled" or start <= now or eid not in espn.index:
            continue
        e = espn.loc[eid]
        # The two sources often swap home and away at neutral sites, so go by team.
        h, a = TEAM_IDS.get(g["homeTeamId"]), TEAM_IDS.get(g["awayTeamId"])
        if {h, a} != {int(e.home_id), int(e.away_id)}:
            continue
        if h not in ratings.ix or a not in ratings.ix:
            continue
        p = ratings.predict([h], [a], [bool(e.neutral_site) or h != int(e.home_id)]).iloc[0]
        lineup = lineups.margin_change(players, h, a) if players is not None else 0.0
        for market in MARKETS:
            books = book_lines(quotes.get(g["id"], []), market)
            if not books:
                continue
            mid = float(np.median(list(books.values())))
            model = float(-p["margin"] - lineup if market == "spread" else p["total"])
            if market == "spread":  # a bigger home number is better for home
                side = "home" if model < mid else "away"
                best = max if side == "home" else min
            else:
                side = "over" if model > mid else "under"
                best = min if side == "over" else max
            book = best(books, key=books.get)
            line = books[book]
            trust, sd = ((cbb_model.SPREAD_TRUST, cbb_model.MARGIN_SD) if market == "spread"
                         else (cbb_model.TOTAL_TRUST, cbb_model.TOTAL_SD))
            edge = line - model if side in ("home", "under") else model - line
            win = cbb_model.win_probability(edge, trust, sd)
            check, fragile = "", False
            if market == "spread" and players is not None:
                check, fragile = injury_check(players, h, a, {h: g["homeTeam"], a: g["awayTeam"]},
                                              side, mid, float(-p["margin"]))
            label = {"home": f"{g['homeTeam']} {line:+.1f}", "away": f"{g['awayTeam']} {-line:+.1f}",
                     "over": f"Over {line:.1f}", "under": f"Under {line:.1f}"}[side]
            rows.append({"game_id": g["id"], "start": start, "away": g["awayTeam"],
                         "home": g["homeTeam"], "market": market, "pick": label, "side": side,
                         "line": line, "book": book, "model": round(model, 1),
                         "gap": round(abs(model - mid), 1),
                         "lineup": round(-lineup, 1) if market == "spread" else 0.0,
                         "market_line": mid, "win_pct": round(100 * win, 1), "check": check, "fragile": fragile})
    b = pd.DataFrame(rows, columns=COLUMNS[:11] + ["lineup", "market_line", "win_pct", "check", "fragile"])
    return b.sort_values(["market", "gap"], ascending=[True, False], ignore_index=True)


def half_and_team_totals(b, odds=-110):
    """First-half spread and team-total numbers worth taking at `odds`.

    There is no feed of posted lines for these, so each is derived from the
    game's spread and total, moved part way to the model. `need` is the worst
    number that still breaks even on that estimate.
    """
    p = -odds / (100 - odds) if odds < 0 else 100 / (odds + 100)
    z = NormalDist().inv_cdf(p)
    up, down = (lambda x: np.ceil(2 * x) / 2), (lambda x: np.floor(2 * x) / 2)
    rows = []

    def add(game, bet, gap, lean, words, need, fair):
        rows.append({**game, "bet": bet, "lean": gap >= lean, "gap": round(gap, 1),
                     "need": words.format(need), "fair": round(fair, 1)})

    for _, g in b.groupby("game_id", sort=False):
        m = g.set_index("market")
        if not {"spread", "total"} <= set(m.index):
            continue
        s, t = m.loc["spread"], m.loc["total"]
        game = {"game": f"{s.away} @ {s.home}", "start": s.start}
        market, model = -HALF_SHARE * s.market_line, -HALF_SHARE * s.model
        est = market + HALF_TRUST * (model - market)  # home first-half margin
        for team, sign in ((s.home, 1), (s.away, -1)):
            if sign * (model - market) > 0:
                add(game, "1st half", abs(model - market), HALF_LEAN,
                    f"{team} {{:+.1f}} or better", up(-sign * est + z * HALF_SD), -sign * est)
        for team, sign in ((s.home, 1), (s.away, -1)):
            market = (t.market_line - sign * s.market_line) / 2
            model = (t.model - sign * s.model) / 2
            est = market + TEAM_TOTAL_TRUST * (model - market)
            over = model > market
            need = down(est - z * TEAM_TOTAL_SD) if over else up(est + z * TEAM_TOTAL_SD)
            add(game, "Team total", abs(model - market), TEAM_TOTAL_LEAN,
                f"{team} {'over' if over else 'under'} {{:.1f}} or "
                f"{'lower' if over else 'higher'}", need, est)
    out = pd.DataFrame(rows, columns=["game", "start", "bet", "lean", "gap", "need", "fair"])
    return out.sort_values(["bet", "gap"], ascending=[True, False], ignore_index=True)


def add_picks(log, b, now):
    new = b[b.gap >= MIN_GAP].copy()
    seen = set(zip(log.game_id, log.market))
    new = new[[k not in seen for k in zip(new.game_id, new.market)]]
    if new.empty:
        return log
    new["logged_at"] = f"{now:%Y-%m-%dT%H:%MZ}"
    new["start"] = [f"{t:%Y-%m-%dT%H:%MZ}" for t in new.start]
    new = new.reindex(columns=COLUMNS).astype(object)
    return new if log.empty else pd.concat([log.astype(object), new], ignore_index=True)


def outcome(market, side, line, home_score, away_score):
    """Points by which a bet beat its line (negative: lost, zero: push)."""
    value = home_score - away_score if market == "spread" else -(home_score + away_score)
    return (value + line) * (1 if side in ("home", "under") else -1)


def grade(log, games, lines):
    """Fill in closing line, closing line value and result for finished games."""
    log = log.astype(object).copy()
    final = {g["id"]: g for g in games if g["status"] == "final"}
    quotes = {g["gameId"]: g["lines"] or [] for g in lines}
    for i, r in log[log.result.isna()].iterrows():
        g = final.get(r.game_id)
        if g is None:
            continue
        hs, as_ = g["homePoints"], g["awayPoints"]
        good = 1 if r.side in ("home", "under") else -1  # direction that helps the bettor
        books = book_lines(quotes.get(r.game_id, []), r.market)
        close = books.get(r.book)
        if close is not None and abs(close - r.line) <= 12:
            log.at[i, "close"], log.at[i, "clv"] = close, (r.line - close) * good
        x = outcome(r.market, r.side, r.line, hs, as_)
        log.at[i, "home_score"], log.at[i, "away_score"] = hs, as_
        log.at[i, "result"] = "win" if x > 0 else "loss" if x < 0 else "push"
    return log


def summary(log):
    """Record by market. Units assume risking 1.1 to win 1 on every pick."""
    rows = []
    for market in MARKETS:
        d = log[log.market == market]
        done = d[d.result.notna()]
        w, l = (done.result == "win").sum(), (done.result == "loss").sum()
        clv = pd.to_numeric(done.clv, errors="coerce").dropna()
        rows.append({"market": market, "open": len(d) - len(done), "wins": w, "losses": l,
                     "pushes": len(done) - w - l,
                     "win %": 100 * w / (w + l) if w + l else np.nan,
                     "units at -110": w - 1.1 * l,
                     "beat close %": 100 * (clv > 0).sum() / (clv != 0).sum()
                     if (clv != 0).any() else np.nan,
                     "avg CLV (pts)": clv.mean()})
    return pd.DataFrame(rows)


def read_log(path=LOG):
    return (pd.read_csv(path) if Path(path).exists() else pd.DataFrame()).reindex(columns=COLUMNS)


def current_board(key, now=None):
    now = now or pd.Timestamp.now("UTC")
    end = now + pd.Timedelta(days=2)
    ratings, _, sched = cbb_model.current()
    return board(fetch("games", key, now, end), fetch("lines", key, now, end),
                 ratings, sched, now, lineups.current()), ratings.day


def score_board(games, lines, ratings, sched, start, players=None, opening=False):
    """`board` for games already played, with the final score and result added."""
    final = {g["id"]: g for g in games if g["status"] == "final"}
    if opening:  # no opening moneylines to check these against
        lines = [{**g, "lines": [{"provider": q["provider"], "spread": q.get("spreadOpen"),
                                  "overUnder": q.get("overUnderOpen")} for q in g["lines"] or []]}
                 for g in lines]
    b = board([{**g, "status": "scheduled"} for g in final.values()], lines, ratings, sched,
              start - pd.Timedelta(seconds=1), players)
    b["away_score"] = [final[i]["awayPoints"] for i in b.game_id]
    b["home_score"] = [final[i]["homePoints"] for i in b.game_id]
    x = [outcome(r.market, r.side, r.line, r.home_score, r.away_score) for r in b.itertuples()]
    b["result"] = ["win" if v > 0 else "loss" if v < 0 else "push" for v in x]
    return b


def past_summary(b):
    """Record for a scored board: flagged picks, then every game."""
    rows = []
    for name, d in ((f"gap {MIN_GAP:.0f}+", b[b.gap >= MIN_GAP]), ("every game", b)):
        for market in MARKETS:
            q = d[d.market == market]
            w, l = (q.result == "win").sum(), (q.result == "loss").sum()
            rows.append({"picks": f"{market}s, {name}",
                         "record": f"{w}-{l}-{len(q) - w - l}",
                         "win %": round(100 * w / (w + l), 1) if w + l else np.nan,
                         "est. win %": round(q.win_pct.mean(), 1),
                         "units": round(w - 1.1 * l, 1)})
    return pd.DataFrame(rows)


def past_board(key, day):
    """Every pick for one date, using only games before it (2 API calls).

    Returns ({"Closing": board, "Opening": board}, model date, unfinished games).
    """
    # 3 AM to 3 AM Eastern keeps late West Coast and Hawaii games on their own date.
    day = pd.Timestamp(day).normalize()
    start, end = ((d + pd.Timedelta(hours=3)).tz_localize("America/New_York").tz_convert("UTC")
                  for d in (day, day + pd.Timedelta(days=1)))
    ratings, _, sched = cbb_model.current(before=day)
    players = lineups.current(before=day)
    games, lines = fetch("games", key, start, end), fetch("lines", key, start, end)
    boards = {name: score_board(games, lines, ratings, sched, start, players, name == "Opening")
              for name in ("Closing", "Opening")}
    waiting = sum(g["status"] in ("scheduled", "in_progress") for g in games)
    return boards, ratings.day, waiting


def main():
    key, now = os.environ["CBBD_API_KEY"], pd.Timestamp.now("UTC")
    log = read_log()
    # Ungraded picks stop being chased after 10 days (postponed games).
    pending = pd.to_datetime(log.start[log.result.isna()], utc=True)
    pending = pending[pending > now - pd.Timedelta(days=10)]
    start = min([now, *pending]) - pd.Timedelta(hours=1)
    end = now + pd.Timedelta(days=2)
    games, lines = fetch("games", key, start, end), fetch("lines", key, start, end)
    ratings, _, sched = cbb_model.current()
    b = board(games, lines, ratings, sched, now, lineups.current())
    log = add_picks(grade(log, games, lines), b, now)
    log.to_csv(LOG, index=False)
    print(f"Model through {ratings.day:%Y-%m-%d}; {b.game_id.nunique()} games with lines; "
          f"{len(log)} picks logged")
    print(summary(log).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
