"""Walk-forward backtest, and rebuild of the preseason priors the app uses.

    python backtest.py                 # downloads ~150 MB to data/ the first time
    python backtest.py --write-priors  # also refreshes priors.json

Each game is predicted from earlier games only. The roster model for a season
is trained on earlier seasons. A team's roster is taken from who played in its
first game, so first games are left out of the scores below.
"""
import argparse
import json

import numpy as np
import pandas as pd
from sklearn.linear_model import RidgeCV

import cbb_model as m

FIRST = 2016
FEATURES = ["last", "last2", "conf", "returning", "transfers", "production",
            "team_quality", "new", "last_x_returning", "last_x_new", "conf_x_new", "last2_x_new"]


def roster_data(season, folder):
    cols = ["game_id", "game_date", "athlete_id", "team_id", "minutes", "points",
            "field_goals_made", "field_goals_attempted", "free_throws_made",
            "free_throws_attempted", "offensive_rebounds", "defensive_rebounds",
            "assists", "steals", "blocks", "turnovers", "fouls"]
    p = m.read("players", season, folder, cols)
    p[cols[4:]] = p[cols[4:]].apply(pd.to_numeric, errors="coerce").fillna(0)
    p = p[(p.minutes > 0) & p.athlete_id.notna()].copy()
    p["gs"] = (p.points + .4 * p.field_goals_made - .7 * p.field_goals_attempted
               - .4 * (p.free_throws_attempted - p.free_throws_made)
               + .7 * p.offensive_rebounds + .3 * p.defensive_rebounds + p.steals
               + .7 * p.assists + .7 * p.blocks - .4 * p.fouls - p.turnovers)
    first = p.sort_values("game_date").drop_duplicates("team_id").set_index("team_id").game_id
    opener = p[p.game_id == p.team_id.map(first)]
    rosters = opener.groupby("team_id").athlete_id.apply(list).to_dict()
    played = p.groupby("team_id").game_id.nunique()
    a = p.groupby(["athlete_id", "team_id"])[["minutes", "gs"]].sum().reset_index()
    a["share"] = a.minutes / a.team_id.map(played) / 200
    a["value"] = (a.gs + 16.8) / (a.minutes + 60) * 40 - 11  # game score per 40, shrunk
    players = {r.athlete_id: (r.team_id, r.share, r.value)
               for r in a.sort_values("minutes").itertuples()}
    return rosters, players


def roster_features(season, net, conf, rosters, players):
    """`net` maps (season, team) to final net rating."""
    by_conf = {}
    for t in conf:
        if (season - 1, t) in net:
            by_conf.setdefault(conf[t], []).append(net[season - 1, t])
    rows = {}
    for t, roster in rosters.items():
        cm = float(np.mean(by_conf.get(conf.get(t), [-8.0])))
        last = net.get((season - 1, t), cm - 3)
        last2 = net.get((season - 2, t), last)
        ret = tra = prod = qual = 0.0
        for a in roster:
            if a in players:
                old, share, value = players[a]
                ret += share * (old == t)
                tra += share * (old != t)
                prod += share * value
                qual += share * net.get((season - 1, old), -15.0)
        new = max(0.0, 1 - ret - tra)
        rows[t] = [last, last2, cm, ret, tra, prod, qual, new,
                   last * ret, last * new, cm * new, last2 * new]
    return pd.DataFrame.from_dict(rows, orient="index", columns=FEATURES)


def walk_forward(folder, last_season):
    net, train, preds, players, last, start = {}, [], [], None, None, None
    for y in range(FIRST, last_season + 1):
        games, sched = m.load_season(y, folder)
        teams = sorted(set(games.team_id_h) | set(games.team_id_a))
        conf = dict(zip(sched.home_id.astype(int), sched.home_conference_id))
        rosters, now_players = roster_data(y, folder)
        feats, roster_net = None, None
        if players is not None:
            feats = roster_features(y, net, conf, {t: r for t, r in rosters.items() if t in teams},
                                    players)
            if train:
                T = pd.concat(train)
                mu, sd = T[FEATURES].mean(), T[FEATURES].std()
                fit = RidgeCV(np.logspace(-1, 3, 12)).fit((T[FEATURES] - mu) / sd, T.net)
                roster_net = dict(zip(feats.index, fit.predict((feats - mu) / sd)))
        start = m.starting_point(teams, last, roster_net)
        r = m.Ratings(start)
        for _, g in games.groupby("date"):
            p = r.predict(g.team_id_h, g.team_id_a, g.neutral)
            preds.append(pd.concat([
                g[["season", "date", "game_id", "margin", "total"]].reset_index(drop=True),
                p.rename(columns={"margin": "pred_margin", "total": "pred_total"})], axis=1))
            r.add_day(g)
        last, players = r.state(), now_players
        net.update({(y, t): v[0] for t, v in last["teams"].items()})
        if feats is not None:
            train.append(feats.assign(net=[net[y, t] for t in feats.index]))
        print(f"{y - 1}-{y % 100:02d}: {len(games)} games", flush=True)
    return pd.concat(preds, ignore_index=True), start


def report(p, folder):
    lines = []
    for y in (s for s in (2026, 2027) if s in set(p.season)):  # seasons with recorded spreads
        b = m.read("pbp", y, folder, ["game_id", "home_team_spread", "game_spread_available"])
        b = b[b.game_spread_available].drop_duplicates("game_id")
        lines.append(b[["game_id", "home_team_spread"]])
    p = p.merge(pd.concat(lines), on="game_id", how="left").rename(
        columns={"home_team_spread": "market"})
    p = p[(p.home_games > 0) & (p.away_games > 0) & (p.season >= 2022)]
    print("\nseason games  margin MAE/SD   total MAE/SD   winners")
    for y, z in p.groupby("season"):
        e, t = z.margin - z.pred_margin, z.total - z.pred_total
        print(f"{y}  {len(z):5d}   {e.abs().mean():5.2f} / {e.std():5.2f}   "
              f"{t.abs().mean():5.2f} / {t.std():5.2f}   "
              f"{((z.pred_margin > 0) == (z.margin > 0)).mean():.1%}")
    k = p[p.market.notna()]
    print("\nAgainst the spread (break-even at -110 is 52.4%)")
    for y, z in k.groupby("season"):
        print(f"{y}: margin MAE model {(z.margin - z.pred_margin).abs().mean():.2f}, "
              f"market {(z.margin - z.market).abs().mean():.2f}")
        for edge in (0, 2, 4):
            s = z[((z.pred_margin - z.market).abs() >= edge) & (z.margin != z.market)]
            win = ((s.pred_margin > s.market) == (s.margin > s.market)).mean()
            print(f"   disagree by {edge}+: {len(s):4d} bets, {win:.1%} "
                  f"(+/- {1.96 * (0.25 / max(1, len(s))) ** 0.5:.1%})")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default="data")
    ap.add_argument("--season", type=int, default=2027)
    ap.add_argument("--write-priors", action="store_true")
    args = ap.parse_args()
    predictions, start = walk_forward(args.folder, args.season)
    report(predictions, args.folder)
    if args.write_priors:
        start["teams"] = {str(t): [round(x, 3) for x in v] for t, v in start["teams"].items()}
        m.PRIORS_FILE.write_text(json.dumps({"season": args.season, "start": start}))
        print("\nWrote", m.PRIORS_FILE.name)
