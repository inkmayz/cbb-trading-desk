import streamlit as st
import pandas as pd
import math

st.set_page_config(
    page_title="CBB Trading Desk",
    page_icon="🏀",
    layout="wide"
)

st.title("🏀 CBB TRADING DESK")
st.caption("Independent College Basketball Market Maker")

st.sidebar.header("Trading Settings")

season = st.sidebar.selectbox(
    "Season",
    ["2026-27", "2025-26"]
)

home_advantage = st.sidebar.slider(
    "Home court advantage",
    0.0, 6.0, 2.5, 0.5
)

margin_sd = st.sidebar.slider(
    "Margin volatility",
    5.0, 20.0, 11.5
)

total_sd = st.sidebar.slider(
    "Total volatility",
    5.0, 25.0, 17.0
)

vig = st.sidebar.slider(
    "Market overround %",
    0.0, 10.0, 4.5
) / 100


def normal_cdf(x, mean, sd):
    return 0.5 * (
        1 + math.erf(
            (x - mean) / (sd * math.sqrt(2))
        )
    )


def american_odds(p):
    p = max(0.0001, min(0.9999, p))
    if p >= 0.5:
        return round(-100 * p / (1-p))
    return round(100 * (1-p) / p)


# ---------- DAILY SCREEN ----------

import hashlib
import importlib
from pathlib import Path

import cbb_model
import daily
import lineups

# After a merge, Streamlit can run the new app.py with the old modules or saved
# tables still in memory. Reload both whenever the files have changed.
code_version = hashlib.sha256(b"".join(
    Path(module.__file__).read_bytes() for module in (cbb_model, lineups, daily)
)).hexdigest()

if getattr(daily, "code_version", None) != code_version:
    for module in (cbb_model, lineups, daily):  # daily uses the other two
        importlib.reload(module)
    st.cache_data.clear()
    st.cache_resource.clear()
    daily.code_version = code_version

st.header("📋 Daily Screen")


@st.cache_data(ttl=1800, show_spinner="Comparing the model to current lines...")
def load_daily_board(api_key):
    return daily.current_board(api_key)


if st.button("LOAD TODAY'S LINES", type="primary"):
    st.session_state["show_daily"] = True

if st.session_state.get("show_daily"):

    try:
        daily_board, daily_through = load_daily_board(st.secrets["CBBD_API_KEY"])
    except KeyError:
        st.error("CBBD_API_KEY is missing from Streamlit Secrets.")
        daily_board = None
    except Exception as error:
        st.error(f"Could not load lines: {error}")
        daily_board = None

    if daily_board is not None:

        st.caption(
            f"Model includes games through {daily_through:%B %d, %Y}. "
            "Lines refresh every 30 minutes."
        )

        if daily_board.empty:
            st.info("No upcoming games have lines yet. Check closer to tip-off.")
        else:
            daily_view = daily_board.assign(
                start=daily_board["start"].dt.tz_convert("America/New_York")
                .dt.strftime("%a %-I:%M %p ET"),
                game=daily_board["away"] + " @ " + daily_board["home"],
                flag=(daily_board["gap"] >= daily.MIN_GAP).map({True: "✅", False: ""})
            )
            for daily_market, daily_title in (
                ("spread", "Spreads"),
                ("total", "Totals (no proven value, track only)")
            ):
                st.subheader(daily_title)
                st.dataframe(
                    daily_view.loc[
                        daily_view["market"] == daily_market,
                        ["flag", "pick", "win_pct", "gap", "model", "lineup", "book",
                         "game", "start"]
                    ],
                    use_container_width=True, hide_index=True,
                    column_config={"win_pct": "est. win %"}
                )
            st.caption(
                "Est. win % counts only the part of the gap that has held up "
                "against closing lines: a quarter for spreads, a tenth for "
                f"totals. You need {cbb_model.BREAK_EVEN:.1%} to break even at "
                "-110, which takes a spread gap of about 3 points."
            )
            st.subheader("First Half & Team Totals")
            half_odds = st.select_slider(
                "Your sportsbook's price", [-125, -120, -115, -110, -105],
                value=-110, key="half_odds"
            )
            half_view = daily.half_and_team_totals(daily_board, half_odds)
            half_view["start"] = half_view["start"].dt.tz_convert(
                "America/New_York").dt.strftime("%a %-I:%M %p ET")
            half_view["lean"] = half_view["lean"].map({True: "✅", False: ""})
            for half_bet in ("1st half", "Team total"):
                st.write(f"**{half_bet}s**")
                st.dataframe(
                    half_view.loc[
                        half_view["bet"] == half_bet,
                        ["lean", "need", "fair", "gap", "game", "start"]
                    ],
                    use_container_width=True, hide_index=True,
                    column_config={"need": "break-even number",
                                   "fair": "fair line"}
                )
            st.caption(
                "Find the line at your sportsbook. If it is worse than the "
                "break-even number, skip it. These are derived from the full-game "
                "lines, not posted lines, and are for paper betting: no edge has "
                "been proven. Fair line is for the team or side named. ✅ marks "
                "the bigger disagreements."
            )

            st.subheader("Injury Check")
            daily_flagged = daily_view[
                (daily_view["market"] == "spread")
                & (daily_view["gap"] >= daily.MIN_GAP)
            ]
            if daily_flagged.empty:
                st.write("No flagged spreads to check.")
            for daily_row in daily_flagged.itertuples():
                if not daily_row.check:
                    st.write(
                        f"**{daily_row.pick}**: no regulars in doubt from recent "
                        "games. Still check for new injuries."
                    )
                    continue
                daily_mark = (
                    "⚠️ depends on who plays" if daily_row.fragile
                    else "holds either way"
                )
                st.write(f"**{daily_row.pick}**: {daily_mark}")
                for daily_note in daily_row.check.split("; "):
                    st.write(f"- {daily_note}")
            st.caption(
                "Edge is in points for the pick. Below "
                f"{daily.MIN_GAP:.0f}, it no longer counts as a pick. Each player "
                "is checked alone, and anyone out "
                f"{lineups.LONG_ABSENCE}+ games in a row is assumed to stay out."
            )

            st.caption(
                "Model is the home spread or the total. ✅ marks a gap of "
                f"{daily.MIN_GAP:.0f}+ points. Lineup is the part of the model spread "
                "that comes from regulars who missed their team's last game. It "
                "cannot see tonight's news, so check injuries first."
            )

st.subheader("Paper Bet Record")
daily_log = daily.read_log()

if daily_log.empty:
    st.info("No picks logged yet. The scheduled GitHub job adds them.")
else:
    st.dataframe(daily.summary(daily_log).round(1),
                 use_container_width=True, hide_index=True)
    st.caption(
        "Beating the closing line (CLV) is the early sign of an edge. "
        "Expect a few hundred graded picks before the record means much. "
        "Break-even at -110 is 52.4%."
    )
    with st.expander("All picks"):
        st.dataframe(
            daily_log[["start", "away", "home", "pick", "book", "model", "gap",
                       "close", "clv", "result"]].iloc[::-1],
            use_container_width=True, hide_index=True
        )

# ---------- PAST RESULTS ----------

st.header("🗓️ Past Results")
st.write("Pick a date to see how the model's picks would have done.")


@st.cache_data(ttl=1800, max_entries=20, show_spinner="Rating teams as of that morning...")
def load_past_board(api_key, day):
    return daily.past_board(api_key, day)


past_today = pd.Timestamp.now("America/New_York").date()
past_first = pd.Timestamp(cbb_model.current_season() - 1, 11, 1).date()
past_day = st.date_input(
    "Date", value=max(past_first, past_today - pd.Timedelta(days=1)),
    min_value=past_first, max_value=max(past_first, past_today), key="past_day"
)

if st.button("SHOW RESULTS"):
    st.session_state["past_shown"] = past_day

if st.session_state.get("past_shown") == past_day:

    past_boards = None
    if "CBBD_API_KEY" not in st.secrets:
        st.error("CBBD_API_KEY is missing from Streamlit Secrets.")
    else:
        try:
            past_boards, past_through, past_waiting = load_past_board(
                st.secrets["CBBD_API_KEY"], past_day)
        except Exception as error:
            st.error(f"Could not load results: {error}")

    if past_boards is not None:

        past_lines = st.radio(
            "Graded against", ["Closing", "Opening"], horizontal=True,
            format_func=lambda name: f"{name} lines", key="past_lines"
        )
        past_board = past_boards[past_lines]
        st.caption(
            (f"Uses games through {past_through:%B %d, %Y}, nothing later."
             if past_through is not None else "No earlier games: preseason ratings only.")
            + (f" {past_waiting} games not final yet." if past_waiting else "")
        )

        if past_board.empty:
            st.info("No finished games with usable lines on this date.")
        else:
            past_board = past_board.assign(
                game=past_board["away"] + " @ " + past_board["home"],
                score=past_board["away_score"].astype(int).astype(str) + "-"
                + past_board["home_score"].astype(int).astype(str),
                mark=past_board["result"].map({"win": "✅", "loss": "❌", "push": "➖"})
            )
            past_flagged = past_board[past_board["gap"] >= daily.MIN_GAP]
            st.dataframe(
                daily.past_summary(past_board),
                use_container_width=True, hide_index=True
            )
            past_all = st.checkbox(
                f"Show every game, not just gaps of {daily.MIN_GAP:.0f}+", key="past_all")
            for past_market, past_title in (("spread", "Spreads"), ("total", "Totals")):
                st.write(f"**{past_title}**")
                past_table = past_board if past_all else past_flagged
                st.dataframe(
                    past_table.loc[
                        past_table["market"] == past_market,
                        ["mark", "pick", "win_pct", "score", "gap", "model", "book", "game"]
                    ],
                    use_container_width=True, hide_index=True,
                    column_config={"mark": "result", "win_pct": "est. win %",
                                   "score": "score (away-home)"}
                )
            st.caption(
                "Each pick takes the best line among the books listed. One day is "
                "mostly luck: judge the model on hundreds of picks. Units "
                "assume -110. Looking up a date uses 2 of your 1,000 monthly API calls."
            )

st.divider()

st.header("1. Matchup Builder")

teams = [
    "Duke", "North Carolina", "Kansas",
    "Kentucky", "UConn", "Houston",
    "Gonzaga", "Arizona", "Purdue",
    "Alabama", "Tennessee", "Michigan State"
]

col1, col2 = st.columns(2)

with col1:
    home = st.selectbox("Home Team", teams)

with col2:
    away = st.selectbox(
        "Away Team",
        [t for t in teams if t != home]
    )

neutral = st.checkbox("Neutral court")

st.header("2. Projection Inputs")

c1, c2 = st.columns(2)

with c1:
    home_rating = st.number_input(
        "Home team power rating",
        value=85.0
    )

with c2:
    away_rating = st.number_input(
        "Away team power rating",
        value=81.0
    )

pace = st.number_input(
    "Projected possessions",
    value=69.0
)

home_offense = st.number_input(
    "Home offensive efficiency",
    value=110.0
)

away_offense = st.number_input(
    "Away offensive efficiency",
    value=108.0
)

home_defense = st.number_input(
    "Home defensive efficiency",
    value=103.0
)

away_defense = st.number_input(
    "Away defensive efficiency",
    value=105.0
)

league_average = st.number_input(
    "D1 average efficiency",
    value=107.0
)

if st.button("GENERATE INDEPENDENT MARKET", type="primary"):

    adjustment = 0 if neutral else home_advantage

    projected_home = (
        pace * (home_offense * away_defense / league_average) / 100
        + adjustment / 2
    )

    projected_away = (
        pace * (away_offense * home_defense / league_average) / 100
        - adjustment / 2
    )

    margin = projected_home - projected_away
    total = projected_home + projected_away

    home_probability = (
        1-normal_cdf(0, margin, margin_sd)
    )

    away_probability = 1-home_probability

    fair_home_odds = american_odds(home_probability)
    fair_away_odds = american_odds(away_probability)

    st.divider()
    st.header("3. Independent Market")

    a, b, c, d = st.columns(4)

    a.metric("Home Projection", f"{projected_home:.1f}")
    b.metric("Away Projection", f"{projected_away:.1f}")
    c.metric("Fair Spread", f"{-margin:+.1f}")
    d.metric("Fair Total", f"{total:.1f}")

    st.subheader("Moneyline")

    a, b = st.columns(2)

    a.metric(
        home,
        f"{fair_home_odds:+d}",
        f"{home_probability:.1%}"
    )

    b.metric(
        away,
        f"{fair_away_odds:+d}",
        f"{away_probability:.1%}"
    )

    st.subheader("Spread and Total")

    spread_probability = 1-normal_cdf(
        0, margin, margin_sd
    )

    over_probability = 1-normal_cdf(
        total, total, total_sd
    )

    st.write(
        f"Home projected spread: {-margin:+.1f}"
    )

    st.write(
        f"Home cover probability at its fair spread: "
        f"{spread_probability:.1%}"
    )

    st.write(
        f"Over probability at projected total: "
        f"{over_probability:.1%}"
    )

    st.caption(
        "Research prototype. These projections use manual "
        "inputs and are not validated sportsbook prices."
    )

st.divider()

st.header("4. Sportsbook Comparison")

st.write(
    "Future module: bookmaker imports, opening lines, "
    "closing lines, fair-price differences and CLV."
)

st.header("5. Trading Desk Development")

st.info(
    "Next upgrades: automated college basketball data, "
    "proprietary team ratings, player projections, "
    "market history and backtesting."
)
# ---------- API CONNECTION TEST ----------

import requests

st.divider()
st.header("6. College Basketball Data Connection")

if st.button("TEST API CONNECTION", type="primary"):

    try:
        api_key = st.secrets["CBBD_API_KEY"]

        response = requests.get(
            "https://api.collegebasketballdata.com/teams",
            headers={
                "Authorization": f"Bearer {api_key}"
            },
            timeout=30
        )

        if response.status_code == 200:
            teams = response.json()

            st.success("API CONNECTION SUCCESSFUL!")

            st.metric("Teams retrieved", len(teams))

            st.write("Sample team records:")
            st.json(teams[:5])

        elif response.status_code == 401:
            st.error("API key was not accepted. Check Secrets.")

        elif response.status_code == 403:
            st.error("Your API access does not permit this request.")

        else:
            st.error(
                f"API returned HTTP {response.status_code}"
            )

    except KeyError:
        st.error("CBBD_API_KEY is missing from Streamlit Secrets.")

    except Exception as error:
        st.error(f"Connection problem: {error}")
# ---------- REAL COLLEGE BASKETBALL TEAMS ----------

@st.cache_data(ttl=3600)
def fetch_cbb_teams():
    import requests

    key = st.secrets["CBBD_API_KEY"]

    response = requests.get(
        "https://api.collegebasketballdata.com/teams",
        headers={
            "Authorization": f"Bearer {key}"
        },
        timeout=30
    )

    response.raise_for_status()
    return response.json()


st.divider()
st.header("7. Live College Basketball Team Database")

if st.button("LOAD REAL COLLEGE TEAMS"):

    try:
        teams = fetch_cbb_teams()

        if teams:
            team_df = pd.DataFrame(teams)

            st.success(
                f"Successfully loaded {len(team_df)} team records!"
            )

            search = st.text_input(
                "Search teams",
                key="team_search"
            )

            if search:
                matches = team_df.astype(str).apply(
                    lambda col: col.str.contains(
                        search,
                        case=False,
                        na=False
                    )
                ).any(axis=1)

                team_df = team_df[matches]

            st.dataframe(
                team_df,
                use_container_width=True,
                hide_index=True
            )
        else:
            st.warning("No team records returned.")

    except Exception as error:
        st.error(f"Team import failed: {error}")
# ---------- HISTORICAL GAME DATA ENGINE ----------

@st.cache_data(ttl=3600)
def fetch_cbb_games(season):
    import requests

    key = st.secrets["CBBD_API_KEY"]

    # The API returns at most 3,000 games per request and a season has
    # about 6,000, so request it in date windows.
    edges = [
        f"{season - 1}-10-01", f"{season - 1}-12-10", f"{season}-01-10",
        f"{season}-02-10", f"{season}-05-01"
    ]

    games = {}

    for start, end in zip(edges, edges[1:]):

        response = requests.get(
            "https://api.collegebasketballdata.com/games",
            headers={
                "Authorization": f"Bearer {key}"
            },
            params={
                "season": season,
                "seasonType": "regular",
                "startDateRange": f"{start}T00:00:00Z",
                "endDateRange": f"{end}T00:00:00Z"
            },
            timeout=60
        )

        response.raise_for_status()
        batch = response.json()

        if len(batch) >= 3000:
            raise RuntimeError(
                f"Hit the 3,000-game limit between {start} and {end}."
            )

        # Unplayed games come back with a 0-0 score.
        games.update(
            (game["id"], game) for game in batch if game["status"] == "final"
        )

    return list(games.values())


st.divider()
st.header("8. Historical Game Data")

selected_season = st.selectbox(
    "Select basketball season",
    [2027, 2026, 2025],
    format_func=lambda x: f"{x-1}-{str(x)[-2:]}"
)

if st.button("IMPORT GAME RESULTS"):

    try:
        games = fetch_cbb_games(selected_season)

        if games:
            games_df = pd.DataFrame(games)

            st.session_state["cbb_games"] = games_df

            st.success(
                f"Imported {len(games_df)} games."
            )

            st.dataframe(
                games_df.head(50),
                use_container_width=True
            )

        else:
            st.warning("No games returned.")

    except Exception as error:
        st.error(f"Game import failed: {error}")


# ---------- PROPRIETARY POWER RATINGS ----------

st.divider()
st.header("9. Independent Team Power Ratings")


def calculate_power_ratings(games_df):

    if games_df is None or games_df.empty:
        return pd.DataFrame()

    required = [
        "homeTeam",
        "awayTeam",
        "homePoints",
        "awayPoints"
    ]

    if not all(col in games_df.columns for col in required):
        st.error(
            "Game response has unexpected fields. "
            "Inspect the imported game records."
        )
        return pd.DataFrame()

    completed = games_df.dropna(
        subset=required
    ).copy()

    completed["home_margin"] = (
        pd.to_numeric(completed["homePoints"])
        - pd.to_numeric(completed["awayPoints"])
    )

    completed["away_margin"] = (
        -completed["home_margin"]
    )

    teams = sorted(
        set(completed["homeTeam"])
        | set(completed["awayTeam"])
    )

    rows = []

    for team in teams:

        team_games = completed[
            (completed["homeTeam"] == team)
            | (completed["awayTeam"] == team)
        ]

        margins = []

        for _, game in team_games.iterrows():

            if game["homeTeam"] == team:
                margins.append(game["home_margin"])
            else:
                margins.append(game["away_margin"])

        rows.append({
            "team": team,
            "games": len(margins),
            "average_margin": (
                sum(margins) / len(margins)
                if margins else 0
            )
        })

    ratings = pd.DataFrame(rows)

    ratings["power_rating"] = (
        ratings["average_margin"]
        - ratings["average_margin"].mean()
    )

    return ratings.sort_values(
        "power_rating",
        ascending=False
    )


if "cbb_games" in st.session_state:

    ratings = calculate_power_ratings(
        st.session_state["cbb_games"]
    )

    if not ratings.empty:

        st.subheader("Team Power Rankings")

        st.dataframe(
            ratings,
            use_container_width=True,
            hide_index=True
        )

        st.download_button(
            "DOWNLOAD POWER RATINGS",
            ratings.to_csv(index=False),
            file_name="cbb_power_ratings.csv",
            mime="text/csv"
        )
# ---------- ADJUSTED RATINGS ENGINE ----------

@st.cache_data(ttl=3600)
def fetch_adjusted_ratings(season):

    import requests

    key = st.secrets["CBBD_API_KEY"]

    headers = {
        "Authorization": f"Bearer {key}"
    }

    base = "https://api.collegebasketballdata.com"

    adjusted_response = requests.get(
        f"{base}/ratings/adjusted",
        headers=headers,
        params={"season": season},
        timeout=30
    )

    adjusted_response.raise_for_status()

    srs_response = requests.get(
        f"{base}/ratings/srs",
        headers=headers,
        params={"season": season},
        timeout=30
    )

    srs_response.raise_for_status()

    return (
        adjusted_response.json(),
        srs_response.json()
    )


st.divider()
st.header("10. Advanced Power Rating Model")

rating_season = st.selectbox(
    "Rating season",
    [2027, 2026],
    index=0,
    key="rating_season"
)

if st.button("GENERATE ADVANCED RATINGS"):

    try:

        adjusted, srs = fetch_adjusted_ratings(
            rating_season
        )

        if not adjusted:
            st.warning(
                "No adjusted ratings available yet."
            )

        else:

            ratings_df = pd.DataFrame(adjusted)

            srs_df = pd.DataFrame(srs)

            if not srs_df.empty:
                ratings_df = ratings_df.merge(
                    srs_df[["teamId", "rating"]],
                    on="teamId",
                    how="left"
                )

            else:
                ratings_df["rating"] = float("nan")

            ratings_df["netRating"] = pd.to_numeric(
                ratings_df["netRating"],
                errors="coerce"
            )

            ratings_df["rating"] = pd.to_numeric(
                ratings_df["rating"],
                errors="coerce"
            )

            ratings_df["net_z"] = (
                ratings_df["netRating"]
                - ratings_df["netRating"].mean()
            ) / ratings_df["netRating"].std()

            ratings_df["srs_z"] = (
                ratings_df["rating"]
                - ratings_df["rating"].mean()
            ) / ratings_df["rating"].std()

            ratings_df["independent_index"] = (
                0.70 * ratings_df["net_z"]
                + 0.30 * ratings_df["srs_z"]
            )

            ratings_df = ratings_df.sort_values(
                "independent_index",
                ascending=False
            )
            st.session_state["advanced_ratings"] = ratings_df.copy()

            ratings_df["model_rank"] = range(
                1, len(ratings_df) + 1
            )

            st.success(
                f"Loaded {len(ratings_df)} team ratings."
            )

            st.caption(
                "Experimental composite: 70% adjusted net "
                "rating z-score + 30% SRS z-score. "
                "This is a research index, not a validated "
                "predictive model."
            )

            st.dataframe(
                ratings_df[
                    [
                        "model_rank",
                        "team",
                        "conference",
                        "offensiveRating",
                        "defensiveRating",
                        "netRating",
                        "rating",
                        "independent_index"
                    ]
                ],
                use_container_width=True,
                hide_index=True
            )

            st.download_button(
                "DOWNLOAD ADVANCED RATINGS",
                ratings_df.to_csv(index=False),
                file_name="cbb_advanced_ratings.csv",
                mime="text/csv"
            )

    except Exception as error:

        st.error(
            f"Advanced ratings error: {error}"
        )
# ---------- INDEPENDENT SCORE PREDICTION SIMULATOR ----------

import math
import random

st.divider()
st.header("11. Independent Score Prediction Simulator")

st.caption(
    "Predicts the game first, compares to the market second. "
    "Primary output: adjusted efficiency x projected possessions. "
    "Historical scoring margin is a validation check only, and the "
    "sportsbook line never feeds the projection."
)


def sim_cdf(x, mean, sd):
    return 0.5 * (1 + math.erf((x - mean) / (sd * math.sqrt(2))))


def sim_american(p):
    p = max(0.0001, min(0.9999, p))
    if p >= 0.5:
        return round(-100 * p / (1 - p))
    return round(100 * (1 - p) / p)


def expected_points(team_adj_o, opp_adj_d, d1_avg, poss):
    """Expected points = (AdjO x opponent AdjD / D1 avg) x possessions / 100."""
    expected_eff = team_adj_o * opp_adj_d / d1_avg
    return expected_eff * poss / 100, expected_eff


def monte_carlo(home_mu, away_mu, msd, tsd, poss, n, seed=7):
    """Simulate final scores. Home/away points are drawn as a correlated
    pair so that the margin SD equals msd and the total SD equals tsd.
    Regulation ties go to overtime (5-minute periods)."""
    rng = random.Random(seed)
    var_team = max(1.0, (msd ** 2 + tsd ** 2) / 4)
    cov = (tsd ** 2 - msd ** 2) / 4
    rho = max(-0.99, min(0.99, cov / var_team))
    sd = math.sqrt(var_team)
    ot_poss = poss * 5 / 40
    h_rate = home_mu / poss
    a_rate = away_mu / poss
    margins, totals, home_wins = [], [], 0
    for _ in range(n):
        z1 = rng.gauss(0, 1)
        z2 = rho * z1 + math.sqrt(1 - rho ** 2) * rng.gauss(0, 1)
        h = round(home_mu + sd * z1)
        a = round(away_mu + sd * z2)
        periods = 0
        while h == a and periods < 4:
            h += max(0, round(rng.gauss(h_rate * ot_poss, 3)))
            a += max(0, round(rng.gauss(a_rate * ot_poss, 3)))
            periods += 1
        if h == a:
            h += 1 if rng.random() < 0.5 else 0
            a += 0 if h > a else 1
        margins.append(h - a)
        totals.append(h + a)
        home_wins += h > a
    return margins, totals, home_wins / n


def pct(values, q):
    s = sorted(values)
    return s[min(len(s) - 1, max(0, int(q * len(s))))]


if "advanced_ratings" not in st.session_state:

    st.warning(
        "First generate your advanced team ratings in Section 10."
    )

else:

    price_df = st.session_state["advanced_ratings"].copy()

    required_columns = ["team", "offensiveRating", "defensiveRating"]

    if not all(c in price_df.columns for c in required_columns):

        st.error(
            "Required rating columns are missing. "
            "Check the imported API fields."
        )

    else:

        price_df = price_df.dropna(subset=required_columns)
        price_df["offensiveRating"] = price_df["offensiveRating"].astype(float)
        price_df["defensiveRating"] = price_df["defensiveRating"].astype(float)

        pace_col = next(
            (c for c in ["pace", "tempo", "adjustedTempo", "possessions"]
             if c in price_df.columns),
            None
        )

        team_list = sorted(price_df["team"].astype(str).unique())

        st.subheader("Matchup")

        c1, c2 = st.columns(2)

        with c1:
            home_team = st.selectbox("Home Team", team_list, key="market_home")

        with c2:
            away_team = st.selectbox(
                "Away Team",
                [t for t in team_list if t != home_team],
                key="market_away"
            )

        def team_row(name):
            return price_df[price_df["team"].astype(str) == name].iloc[0]

        h_row, a_row = team_row(home_team), team_row(away_team)

        d1_avg = float(price_df["offensiveRating"].mean())

        # ----- Projected possessions (calculated independently) -----
        auto_poss = None
        if pace_col:
            paces = pd.to_numeric(price_df[pace_col], errors="coerce")
            avg_pace = float(paces.mean())
            hp_, ap_ = (pd.to_numeric(pd.Series([h_row[pace_col], a_row[pace_col]]),
                                      errors="coerce").tolist())
            if avg_pace and not (pd.isna(hp_) or pd.isna(ap_)):
                auto_poss = hp_ * ap_ / avg_pace

        st.subheader("Model Inputs")

        c1, c2, c3, c4 = st.columns(4)

        with c1:
            possessions = st.number_input(
                "Projected possessions",
                50.0, 90.0,
                float(round(auto_poss, 1)) if auto_poss else 68.0,
                0.5,
                help=("Pre-filled from both teams' tempo "
                      "(home pace x away pace / D1 pace)."
                      if auto_poss else
                      "No tempo field in the ratings feed; enter "
                      "possessions from your own pace model.")
            )

        with c2:
            home_court = st.number_input(
                "Home-court advantage (points)",
                0.0, 8.0, 2.5, 0.5,
                help="Applied separately. Adjusted efficiencies are "
                     "neutral-site, so HCA is not already in the ratings."
            )

        with c3:
            margin_sd = st.number_input(
                "Margin standard deviation", 5.0, 20.0, 11.5, 0.5
            )

        with c4:
            total_sd = st.number_input(
                "Total standard deviation", 5.0, 25.0, 17.0, 0.5
            )

        c1, c2, c3 = st.columns(3)

        with c1:
            neutral_court = st.checkbox("Neutral court", key="market_neutral_court")

        with c2:
            baseline_adj = st.number_input(
                "Scoring baseline adjustment (pts per 100 poss)",
                -5.0, 5.0, -0.9, 0.1,
                help="Average-vs-average matchups have scored ~0.9 per 100 "
                     "below the ratings' D1 mean this season."
            )

        with c3:
            n_sims = st.select_slider(
                "Monte Carlo simulations",
                [1000, 5000, 10000, 25000, 50000],
                value=10000
            )

        form_weight = st.slider(
            "Recent-form weight (regression toward season level)",
            0.0, 0.5, 0.15, 0.05,
            help="Share of each team's last-5 vs season margin gap that is "
                 "added. 0.15 = regress 85% back to the season level. "
                 "Needs game results imported in Section 8."
        )

        st.subheader("Market (comparison only, never used in the projection)")

        c1, c2 = st.columns(2)

        with c1:
            market_spread = st.number_input(
                "Sportsbook home spread (e.g. -6.5)",
                -60.0, 60.0, 0.0, 0.5, key="sim_mkt_spread"
            )

        with c2:
            market_total = st.number_input(
                "Sportsbook total", 0.0, 260.0, 0.0, 0.5, key="sim_mkt_total"
            )

        # ----- Historical / results data (validation only) -----
        games_df = st.session_state.get("cbb_games")

        def team_results(name):
            if games_df is None or games_df.empty:
                return None
            g = games_df.dropna(
                subset=["homeTeam", "awayTeam", "homePoints", "awayPoints"]
            )
            g = g[(g["homeTeam"] == name) | (g["awayTeam"] == name)].copy()
            if g.empty:
                return None
            date_col = next(
                (c for c in ["startDate", "startTime", "date"] if c in g.columns),
                None
            )
            if date_col:
                g = g.sort_values(date_col)
            m = [
                (float(r["homePoints"]) - float(r["awayPoints"]))
                * (1 if r["homeTeam"] == name else -1)
                for _, r in g.iterrows()
            ]
            mean = sum(m) / len(m)
            sd = (sum((x - mean) ** 2 for x in m) / max(1, len(m) - 1)) ** 0.5
            last5 = m[-5:]
            return {
                "games": len(m),
                "avg_margin": mean,
                "margin_sd": sd,
                "last5": sum(last5) / len(last5),
            }

        if st.button("RUN SIMULATOR", type="primary"):

            hca = 0.0 if neutral_court else home_court

            # ===== A. Efficiency-based projection (primary) =====
            h_pts, h_eff = expected_points(
                float(h_row["offensiveRating"]),
                float(a_row["defensiveRating"]),
                d1_avg, possessions
            )
            a_pts, a_eff = expected_points(
                float(a_row["offensiveRating"]),
                float(h_row["defensiveRating"]),
                d1_avg, possessions
            )
            base_shift = baseline_adj * possessions / 100
            h_pts += base_shift + hca / 2
            a_pts += base_shift - hca / 2

            # ----- Recent form (regressed), shown separately -----
            h_res, a_res = team_results(home_team), team_results(away_team)
            form_adj = 0.0
            if h_res and a_res and form_weight > 0:
                h_form = form_weight * (h_res["last5"] - h_res["avg_margin"])
                a_form = form_weight * (a_res["last5"] - a_res["avg_margin"])
                form_adj = max(-3.0, min(3.0, h_form - a_form))
            h_pts += form_adj / 2
            a_pts -= form_adj / 2

            eff_margin = h_pts - a_pts
            eff_total = h_pts + a_pts

            # ===== B. Historical / results-based reference =====
            ref_margin = None
            if "rating" in price_df.columns:
                hs, as_ = h_row.get("rating"), a_row.get("rating")
                if pd.notna(hs) and pd.notna(as_):
                    ref_margin = float(hs) - float(as_) + hca

            # ===== Monte Carlo =====
            margins, totals, p_home = monte_carlo(
                h_pts, a_pts, margin_sd, total_sd, possessions, int(n_sims)
            )

            st.session_state["last_market"] = {
                "home": home_team,
                "away": away_team,
                "home_points": h_pts,
                "away_points": a_pts,
                "margin": eff_margin,
                "total": eff_total,
                "home_win": p_home,
                "away_win": 1 - p_home,
                "h_eff": h_eff, "a_eff": a_eff,
                "form_adj": form_adj,
                "ref_margin": ref_margin,
                "h_res": h_res, "a_res": a_res,
                "margins": margins, "totals": totals,
                "possessions": possessions, "hca": hca,
                "market_spread": market_spread,
                "market_total": market_total,
                "h_net": float(h_row["offensiveRating"]) - float(h_row["defensiveRating"]),
                "a_net": float(a_row["offensiveRating"]) - float(a_row["defensiveRating"]),
            }

        market = st.session_state.get("last_market")

        if (
            market and "margins" in market
            and market["home"] == home_team
            and market["away"] == away_team
        ):

            st.divider()
            st.subheader("Projected Score")

            a, b, c, d = st.columns(4)
            a.metric(home_team, f'{market["home_points"]:.1f}',
                     f'{market["h_eff"]:.1f} pts/100')
            b.metric(away_team, f'{market["away_points"]:.1f}',
                     f'{market["a_eff"]:.1f} pts/100')
            c.metric("Projected margin (home)", f'{market["margin"]:+.1f}')
            d.metric("Projected total", f'{market["total"]:.1f}')

            if market["form_adj"]:
                st.caption(
                    f'Includes recent-form adjustment of '
                    f'{market["form_adj"]:+.1f} (home), regressed.'
                )

            # ----- Three separate outputs -----
            st.subheader("Three Projection Outputs")

            ms = market["market_spread"]
            rows = [
                {"Output": "A. Efficiency-based fair spread (PRIMARY)",
                 "Home spread": f'{-market["margin"]:+.1f}',
                 "Role": "Model projection"},
                {"Output": "B. Results-based reference spread (SRS)",
                 "Home spread": (f'{-market["ref_margin"]:+.1f}'
                                 if market["ref_margin"] is not None else "n/a"),
                 "Role": "Validation only, never averaged in"},
                {"Output": "C. Market spread",
                 "Home spread": f'{ms:+.1f}' if ms else "not entered",
                 "Role": "External benchmark only"},
            ]
            st.dataframe(pd.DataFrame(rows), use_container_width=True,
                         hide_index=True)

            # ----- Diagnostics: efficiency vs results -----
            if market["ref_margin"] is not None:
                gap = market["margin"] - market["ref_margin"]
                st.subheader("Validation: Efficiency vs Historical Results")
                st.write(
                    f'Efficiency projects **{market["margin"]:+.1f}**, '
                    f'results-based reference **{market["ref_margin"]:+.1f}**: '
                    f'gap **{gap:+.1f}** points.'
                )
                notes = []
                avg_poss = 68.0
                pace_effect = (market["h_net"] - market["a_net"]) * (
                    market["possessions"] - avg_poss) / 100
                if abs(pace_effect) >= 1:
                    notes.append(
                        f"Pace: projected possessions ({market['possessions']:.1f}) "
                        f"vs a typical game ({avg_poss:.0f}) moves the efficiency "
                        f"margin by {pace_effect:+.1f}. SRS is per game at each "
                        f"team's usual pace."
                    )
                hr, ar = market["h_res"], market["a_res"]
                if hr and ar:
                    raw = hr["avg_margin"] - ar["avg_margin"] + market["hca"]
                    sched = market["ref_margin"] - raw
                    if abs(sched) >= 2:
                        notes.append(
                            f"Schedule strength: raw average margins imply "
                            f"{raw:+.1f}; opponent adjustment moves it {sched:+.1f}."
                        )
                    for nm, rr in ((market["home"], hr), (market["away"], ar)):
                        if rr["margin_sd"] >= 15:
                            notes.append(
                                f"Scoring variance: {nm} margins swing a lot "
                                f"(SD {rr['margin_sd']:.1f} over {rr['games']} games), "
                                f"so its results-based rating is noisy."
                            )
                        if abs(rr["last5"] - rr["avg_margin"]) >= 8:
                            notes.append(
                                f"Form: {nm} last 5 average {rr['last5']:+.1f} "
                                f"vs season {rr['avg_margin']:+.1f}."
                            )
                else:
                    notes.append(
                        "Import game results in Section 8 to diagnose "
                        "schedule, variance and form."
                    )
                if abs(gap) < 2:
                    st.success("Projections agree within 2 points.")
                else:
                    st.warning(
                        "Projections differ by 2+ points. Investigate before "
                        "trusting the number. Do not average the two."
                    )
                for n_ in notes:
                    st.write("- " + n_)

            # ----- Monte Carlo distribution -----
            st.subheader(f'Monte Carlo ({len(market["margins"]):,} simulations)')

            mg, tt = market["margins"], market["totals"]
            a, b, c = st.columns(3)
            a.metric(f'{market["home"]} win', f'{market["home_win"]:.1%}',
                     f'{sim_american(market["home_win"]):+d}')
            b.metric(f'{market["away"]} win', f'{market["away_win"]:.1%}',
                     f'{sim_american(market["away_win"]):+d}')
            c.metric("Median score",
                     f'{market["home"][:12]} {pct(mg,0.5):+d} | total {pct(tt,0.5)}')

            st.dataframe(pd.DataFrame({
                "Percentile": ["10th", "25th", "50th", "75th", "90th"],
                "Home margin": [pct(mg, q) for q in (.1, .25, .5, .75, .9)],
                "Total": [pct(tt, q) for q in (.1, .25, .5, .75, .9)],
            }), use_container_width=True, hide_index=True)

            hist = pd.Series(mg).clip(-40, 40).value_counts().sort_index()
            st.bar_chart(hist)

            # ----- Market comparison (second) -----
            if market["market_spread"] or market["market_total"]:
                st.subheader("Compared to the Market")
                n = len(mg)
                if market["market_spread"]:
                    line = market["market_spread"]
                    cover = sum(1 for m in mg if m + line > 0) / n
                    push = sum(1 for m in mg if m + line == 0) / n
                    st.write(
                        f"Home {line:+.1f}: model covers {cover:.1%} "
                        f"(push {push:.1%}); away covers {1-cover-push:.1%}. "
                        f"Model vs market: {(-market['margin']) - line:+.1f} points "
                        f"on the home spread."
                    )
                if market["market_total"]:
                    line = market["market_total"]
                    over = sum(1 for t in tt if t > line) / n
                    under = sum(1 for t in tt if t < line) / n
                    st.write(
                        f"Total {line:.1f}: Over {over:.1%}, Under {under:.1%}. "
                        f"Model vs market: {market['total'] - line:+.1f}."
                    )

            # ----- Prediction log -----
            if st.button("LOG THIS PREDICTION"):
                log = st.session_state.setdefault("prediction_log", [])
                log.append({
                    "home": market["home"], "away": market["away"],
                    "eff_spread": round(-market["margin"], 1),
                    "ref_spread": (round(-market["ref_margin"], 1)
                                   if market["ref_margin"] is not None else None),
                    "market_spread": market["market_spread"] or None,
                    "proj_total": round(market["total"], 1),
                    "market_total": market["market_total"] or None,
                    "home_win_prob": round(market["home_win"], 4),
                    "final_home": None, "final_away": None,
                    "closing_spread": None, "closing_total": None,
                })
                st.success(f'Logged ({len(log)} predictions this session).')

        # ----- Tracking & calibration -----
        st.subheader("Prediction Tracking & Calibration")

        log = st.session_state.get("prediction_log", [])
        if log:
            st.download_button(
                "DOWNLOAD PREDICTION LOG",
                pd.DataFrame(log).to_csv(index=False),
                file_name="prediction_log.csv",
                mime="text/csv"
            )

        graded = st.file_uploader(
            "Upload a prediction log with finals filled in "
            "(final_home, final_away, closing_spread, closing_total)",
            type="csv", key="graded_log"
        )

        if graded is not None:
            g = pd.read_csv(graded).dropna(subset=["final_home", "final_away"])
            if g.empty:
                st.info("No graded rows yet.")
            else:
                g["margin"] = g["final_home"] - g["final_away"]
                g["total"] = g["final_home"] + g["final_away"]
                mae_m = (g["margin"] + g["eff_spread"]).abs().mean()
                mae_t = (g["total"] - g["proj_total"]).abs().mean()
                brier = ((g["home_win_prob"] - (g["margin"] > 0)) ** 2).mean()
                a, b, c = st.columns(3)
                a.metric("Margin error (MAE)", f"{mae_m:.2f}")
                b.metric("Total error (MAE)", f"{mae_t:.2f}")
                c.metric("Win-prob Brier score", f"{brier:.3f}")
                if "closing_spread" in g and g["closing_spread"].notna().any():
                    cs = g.dropna(subset=["closing_spread"])
                    side = ((-cs["eff_spread"]) + cs["closing_spread"]).apply(
                        lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
                    res = (cs["margin"] + cs["closing_spread"]).apply(
                        lambda x: 1 if x > 0 else (-1 if x < 0 else 0))
                    m = (side != 0) & (res != 0)
                    w = int((side[m] == res[m]).sum())
                    l = int(m.sum()) - w
                    st.write(
                        f"Against the closing spread: **{w}-{l}** "
                        f"({(w / max(1, w + l)):.1%})."
                    )
                g["bucket"] = (g["home_win_prob"] * 10).clip(0, 9.99).astype(int) / 10
                cal = g.groupby("bucket").agg(
                    games=("margin", "size"),
                    predicted=("home_win_prob", "mean"),
                    actual=("margin", lambda s: (s > 0).mean())
                ).reset_index(drop=True)
                st.write("Calibration (predicted vs actual home win rate):")
                st.dataframe(cal.round(3), use_container_width=True,
                             hide_index=True)

# ---------- WALK-FORWARD MODEL ----------

st.divider()
st.header("11B. Walk-Forward Model (backtested)")

st.caption(
    "Opponent-adjusted offense, defense and pace, re-solved from every "
    "completed game this season, starting from a roster-based preseason "
    "rating. No API key needed. Run backtest.py to reproduce its record."
)


@st.cache_resource(ttl=3 * 3600, show_spinner="Rating every D1 team...")
def load_walk_forward():
    return (*cbb_model.current(), lineups.current())


if st.button("LOAD WALK-FORWARD MODEL", type="primary"):
    st.session_state["use_walk_forward"] = True

if st.session_state.get("use_walk_forward"):

    try:
        wf_ratings, wf_table, wf_schedule, wf_players = load_walk_forward()
    except Exception as error:
        st.error(f"Could not load game data: {error}")
        wf_table = None

    if wf_table is not None:

        st.caption(f"Includes games through {wf_ratings.day:%B %d, %Y}.")

        wf_columns = {
            "home_points": "home pts", "away_points": "away pts",
            "margin": "home margin", "home_games": None, "away_games": None
        }

        st.subheader("Upcoming Games")
        st.caption("Before any adjustment for missing players.")
        wf_days = st.slider("Days ahead", 1, 14, 3, key="wf_days")
        wf_slate = cbb_model.upcoming(wf_ratings, wf_schedule, wf_days)

        if wf_slate.empty:
            st.info("No D1 games scheduled in this window. Try more days.")
        else:
            st.dataframe(wf_slate.round(1), use_container_width=True,
                         hide_index=True, column_config=wf_columns)

        with st.expander("Team ratings"):
            st.dataframe(wf_table.drop(columns="id").round(1),
                         use_container_width=True, hide_index=True)

        st.subheader("Price a Matchup")
        wf_ids = dict(zip(wf_table["team"], wf_table["id"]))
        wf_names = sorted(wf_ids)
        c1, c2 = st.columns(2)
        wf_home = c1.selectbox("Home Team", wf_names, key="wf_home")
        wf_away = c2.selectbox(
            "Away Team", [t for t in wf_names if t != wf_home], key="wf_away"
        )
        wf_neutral = st.checkbox("Neutral court", key="wf_neutral")

        wf_p = wf_ratings.predict(
            [wf_ids[wf_home]], [wf_ids[wf_away]], [wf_neutral]
        ).iloc[0].copy()

        # ----- Who's out: starts from each team's last game -----
        wf_out, wf_edited = {}, False
        for wf_col, wf_team in zip(st.columns(2), (wf_home, wf_away)):
            wf_roster = wf_players[wf_players["team_id"] == wf_ids[wf_team]]
            wf_label = {
                f"{r.player} ({r.mpg:.0f} min)": r.athlete_id
                for r in wf_roster.itertuples()
            }
            wf_missed = set(
                wf_roster.loc[~wf_roster["played_last"], "athlete_id"]
            )
            wf_default = [k for k, v in wf_label.items() if v in wf_missed]
            wf_pick = wf_col.multiselect(
                f"Out for {wf_team}", list(wf_label), default=wf_default,
                key=f"wf_out_{wf_ids[wf_team]}",
                help="Regulars (20+ minutes a game). Starts with anyone who "
                     "missed the last game."
            )
            wf_out[wf_team] = [wf_label[k] for k in wf_pick]
            wf_edited |= set(wf_pick) != set(wf_default)

        wf_shift = lineups.margin_change(
            wf_players, wf_ids[wf_home], wf_ids[wf_away],
            *((wf_out[wf_home], wf_out[wf_away]) if wf_edited else ())
        )
        wf_p["margin"] += wf_shift
        wf_p["home_points"] += wf_shift / 2
        wf_p["away_points"] -= wf_shift / 2

        a, b, c, d = st.columns(4)
        a.metric(wf_home, f"{wf_p['home_points']:.1f}")
        b.metric(wf_away, f"{wf_p['away_points']:.1f}")
        c.metric("Fair home spread", f"{-wf_p['margin']:+.1f}")
        d.metric("Fair total", f"{wf_p['total']:.1f}")

        st.caption(
            f"Two-thirds of games land within {cbb_model.MARGIN_SD:.0f} points "
            f"of the margin and {cbb_model.TOTAL_SD:.0f} of the total. "
            f"Missing players move the home margin {wf_shift:+.1f} here; the "
            "total is not adjusted. Players already out a while are mostly "
            "built into the ratings."
        )

        if st.button("USE IN SECTIONS 12-14", key="wf_use"):
            st.session_state["last_market"] = {
                "home": wf_home, "away": wf_away,
                "margin": float(wf_p["margin"]), "total": float(wf_p["total"]),
            }
            for wf_key in ("spread_home_line", "market_total_line",
                           "desk_quoted_spread", "desk_quoted_total"):
                st.session_state.pop(wf_key, None)

        st.warning(
            "In backtests this model has not shown a reliable edge over the "
            "spread. A large gap to the market more often means missing news "
            "than a good bet. Sections 12 and 13 count only the share of a "
            "gap that has held up in testing."
        )

# ---------- SPREAD AND TOTALS MARKET PRICER ----------

st.divider()
st.header("12. Spread & Totals Trading Screen")

if "last_market" not in st.session_state:

    st.info("Generate a matchup in Section 11 first.")

else:

    market = st.session_state["last_market"]

    mu = market["margin"]
    projected_total = market["total"]

    st.caption(
        f'{market["away"]} @ {market["home"]} | '
        "Independent model pricing"
    )

    def market_cdf(x, mean, sd):
        return 0.5 * (
            1 + math.erf(
                (x - mean) / (sd * math.sqrt(2))
            )
        )

    def market_american_odds(p):

        p = max(0.0001, min(0.9999, p))

        if p >= 0.5:
            return round(-100 * p / (1-p))

        return round(100 * (1-p) / p)

    def implied_probability(odds):

        if odds < 0:
            return abs(odds) / (abs(odds) + 100)

        return 100 / (odds + 100)

    def expected_value(p, odds):

        if odds < 0:
            profit = 10000 / abs(odds)
        else:
            profit = odds

        return (
            p * profit - (1-p) * 100
        )

    st.subheader("Spread Market")

    home_line = st.number_input(
        "Home spread handicap",
        value=round(-mu * 2) / 2,
        step=0.5,
        key="spread_home_line"
    )

    away_line = -home_line

    margin_sd_market = st.number_input(
        "Margin volatility",
        min_value=5.0,
        max_value=20.0,
        value=11.5,
        step=0.5,
        key="spread_market_sd"
    )

    spread_trust = st.slider(
        "Share of the gap to trust (spread)",
        0.0, 1.0, cbb_model.SPREAD_TRUST, 0.05,
        help="The market is usually closer than the model. In testing, about "
             "a quarter of the gap held up against closing lines. 1.0 takes "
             "the model at face value."
    )

    home_cover = 1 - market_cdf(
        -home_line,
        -home_line + spread_trust * (mu + home_line),
        margin_sd_market
    )

    away_cover = 1 - home_cover

    st.write(
        f"**{market['home']} {home_line:+.1f}**"
    )

    st.metric(
        "Home cover probability",
        f"{home_cover:.2%}"
    )

    st.metric(
        "Home fair spread odds",
        f"{market_american_odds(home_cover):+d}"
    )

    st.write(
        f"**{market['away']} {away_line:+.1f}**"
    )

    st.metric(
        "Away cover probability",
        f"{away_cover:.2%}"
    )

    st.metric(
        "Away fair spread odds",
        f"{market_american_odds(away_cover):+d}"
    )

    st.divider()
    st.subheader("Game Total Market")

    total_line = st.number_input(
        "Sportsbook total line",
        value=round(projected_total * 2) / 2,
        step=0.5,
        key="market_total_line"
    )

    total_sd_market = st.number_input(
        "Total volatility",
        min_value=5.0,
        max_value=25.0,
        value=17.0,
        step=0.5,
        key="market_total_sd"
    )

    total_trust = st.slider(
        "Share of the gap to trust (total)",
        0.0, 1.0, cbb_model.TOTAL_TRUST, 0.05,
        help="In testing, almost none of the gap held up against closing totals."
    )

    over_probability = 1 - market_cdf(
        total_line,
        total_line + total_trust * (projected_total - total_line),
        total_sd_market
    )

    under_probability = 1 - over_probability

    a, b = st.columns(2)

    a.metric(
        "Over probability",
        f"{over_probability:.2%}"
    )

    a.metric(
        "Fair Over odds",
        f"{market_american_odds(over_probability):+d}"
    )

    b.metric(
        "Under probability",
        f"{under_probability:.2%}"
    )

    b.metric(
        "Fair Under odds",
        f"{market_american_odds(under_probability):+d}"
    )

    st.divider()
    st.subheader("Sportsbook Price Comparison")

    st.caption(
        "Enter prices from a sportsbook to compare "
        "its offered odds with your model."
    )

    book_home = st.number_input(
        "Sportsbook home spread odds",
        value=-110,
        step=5,
        key="book_home_spread"
    )

    book_away = st.number_input(
        "Sportsbook away spread odds",
        value=-110,
        step=5,
        key="book_away_spread"
    )

    book_over = st.number_input(
        "Sportsbook Over odds",
        value=-110,
        step=5,
        key="book_over"
    )

    book_under = st.number_input(
        "Sportsbook Under odds",
        value=-110,
        step=5,
        key="book_under"
    )

    if st.button(
        "COMPARE MARKET PRICES",
        key="compare_market_prices"
    ):

        prices = [
            book_home,
            book_away,
            book_over,
            book_under
        ]

        if any(x == 0 for x in prices):

            st.error("American odds cannot equal zero.")

        else:

            comparisons = [
                ("Home spread", home_cover, book_home),
                ("Away spread", away_cover, book_away),
                ("Over", over_probability, book_over),
                ("Under", under_probability, book_under)
            ]

            results = []

            for name, model_p, book_odds in comparisons:

                book_p = implied_probability(book_odds)

                results.append({
                    "Market": name,
                    "Model probability": model_p,
                    "Book implied probability": book_p,
                    "Probability difference": model_p - book_p,
                    "Model fair odds": market_american_odds(model_p),
                    "Book odds": book_odds,
                    "Model EV per $100 stake": expected_value(
                        model_p,
                        book_odds
                    )
                })

            comparison_df = pd.DataFrame(results)

            st.dataframe(
                comparison_df.style.format({
                    "Model probability": "{:.2%}",
                    "Book implied probability": "{:.2%}",
                    "Probability difference": "{:+.2%}",
                    "Model EV per $100 stake": "${:+.2f}"
                }),
                use_container_width=True,
                hide_index=True
            )

            st.caption(
                "EV assumes the model probability is correct. "
                "It excludes pushes, limits, fees and execution "
                "risk. Positive estimated EV is not proof of "
                "a profitable opportunity."
            )
# ---------- MULTI-SPORTSBOOK TRADING SCREEN ----------

st.divider()
st.header("13. Sportsbook Trading Desk")

if "last_market" not in st.session_state:

    st.warning(
        "Generate a matchup in Section 11 first."
    )

else:

    import datetime

    market = st.session_state["last_market"]

    st.caption(
        f'{market["away"]} @ {market["home"]}'
    )

    st.session_state.setdefault(
        "sportsbook_quotes", []
    )

    st.subheader("Enter Sportsbook Prices")

    with st.form("sportsbook_quote_form"):

        book_name = st.text_input(
            "Sportsbook name",
            placeholder="Example: DraftKings",
            key="desk_book_name"
        )

        c1, c2 = st.columns(2)

        with c1:

            quoted_spread = st.number_input(
                "Home spread",
                value=float(
                    round(-market["margin"] * 2) / 2
                ),
                step=0.5,
                key="desk_quoted_spread"
            )

            home_odds = st.number_input(
                "Home spread odds",
                value=-110,
                step=5,
                key="desk_home_odds"
            )

            away_odds = st.number_input(
                "Away spread odds",
                value=-110,
                step=5,
                key="desk_away_odds"
            )

        with c2:

            quoted_total = st.number_input(
                "Game total",
                value=float(
                    round(market["total"] * 2) / 2
                ),
                step=0.5,
                key="desk_quoted_total"
            )

            over_odds = st.number_input(
                "Over odds",
                value=-110,
                step=5,
                key="desk_over_odds"
            )

            under_odds = st.number_input(
                "Under odds",
                value=-110,
                step=5,
                key="desk_under_odds"
            )

        submitted = st.form_submit_button(
            "SAVE SPORTSBOOK QUOTE",
            type="primary"
        )

    if submitted:

        if not book_name.strip():

            st.error("Enter a sportsbook name.")

        elif any(
            x == 0
            for x in [
                home_odds,
                away_odds,
                over_odds,
                under_odds
            ]
        ):

            st.error("Odds cannot equal zero.")

        else:

            quote = {
                "date": datetime.datetime.now().isoformat(
                    timespec="seconds"
                ),
                "home_team": market["home"],
                "away_team": market["away"],
                "sportsbook": book_name.strip(),
                "home_spread": quoted_spread,
                "home_odds": home_odds,
                "away_odds": away_odds,
                "total": quoted_total,
                "over_odds": over_odds,
                "under_odds": under_odds
            }

            st.session_state[
                "sportsbook_quotes"
            ].append(quote)

            st.success(
                f"Saved quote from {book_name}."
            )

    # Only compare quotes for the selected matchup.

    matchup_quotes = [
        q for q in st.session_state[
            "sportsbook_quotes"
        ]
        if q["home_team"] == market["home"]
        and q["away_team"] == market["away"]
    ]

    if matchup_quotes:

        quotes_df = pd.DataFrame(matchup_quotes)

        st.divider()
        st.subheader("Market Consensus")

        spread_consensus = quotes_df[
            "home_spread"
        ].median()

        total_consensus = quotes_df[
            "total"
        ].median()

        a, b, c = st.columns(3)

        a.metric(
            "Sportsbooks tracked",
            len(quotes_df)
        )

        b.metric(
            "Consensus home spread",
            f"{spread_consensus:+.1f}"
        )

        c.metric(
            "Consensus total",
            f"{total_consensus:.1f}"
        )

        st.subheader("Book-by-Book Quotes")

        st.dataframe(
            quotes_df[
                [
                    "sportsbook",
                    "home_spread",
                    "home_odds",
                    "away_odds",
                    "total",
                    "over_odds",
                    "under_odds"
                ]
            ],
            use_container_width=True,
            hide_index=True
        )

        # Calculate no-vig probabilities.

        def desk_implied_probability(odds):

            if odds < 0:
                return abs(odds) / (
                    abs(odds) + 100
                )

            return 100 / (odds + 100)

        def desk_cdf(x, mean, sd):

            return 0.5 * (
                1 + math.erf(
                    (x - mean) /
                    (sd * math.sqrt(2))
                )
            )

        margin_sd = 11.5
        total_sd = 17.0

        results = []

        for q in matchup_quotes:

            # Spread no-vig calculation.

            raw_home = desk_implied_probability(
                q["home_odds"]
            )

            raw_away = desk_implied_probability(
                q["away_odds"]
            )

            spread_sum = raw_home + raw_away

            fair_book_home = (
                raw_home / spread_sum
            )

            model_home_cover = 1 - desk_cdf(
                -q["home_spread"],
                -q["home_spread"] + cbb_model.SPREAD_TRUST
                * (market["margin"] + q["home_spread"]),
                margin_sd
            )

            # Total no-vig calculation.

            raw_over = desk_implied_probability(
                q["over_odds"]
            )

            raw_under = desk_implied_probability(
                q["under_odds"]
            )

            total_sum = raw_over + raw_under

            fair_book_over = (
                raw_over / total_sum
            )

            model_over = 1 - desk_cdf(
                q["total"],
                q["total"] + cbb_model.TOTAL_TRUST
                * (market["total"] - q["total"]),
                total_sd
            )

            results.append({
                "Sportsbook": q["sportsbook"],
                "Book no-vig home probability": fair_book_home,
                "Model home cover probability": model_home_cover,
                "Home probability difference": (
                    model_home_cover - fair_book_home
                ),
                "Book no-vig over probability": fair_book_over,
                "Model over probability": model_over,
                "Over probability difference": (
                    model_over - fair_book_over
                )
            })

        comparison = pd.DataFrame(results)

        st.divider()
        st.subheader("Model vs Sportsbook")

        st.dataframe(
            comparison.style.format({
                "Book no-vig home probability": "{:.2%}",
                "Model home cover probability": "{:.2%}",
                "Home probability difference": "{:+.2%}",
                "Book no-vig over probability": "{:.2%}",
                "Model over probability": "{:.2%}",
                "Over probability difference": "{:+.2%}"
            }),
            use_container_width=True,
            hide_index=True
        )

        st.caption(
            "Positive probability differences indicate "
            "the model estimates a higher probability than "
            "the book's no-vig probability. These are "
            "model disagreements, not verified betting edges. "
            "The calculations assume normal distributions "
            "and do not model pushes."
        )

        st.download_button(
            "DOWNLOAD SPORTSBOOK QUOTES",
            quotes_df.to_csv(index=False),
            file_name="cbb_sportsbook_quotes.csv",
            mime="text/csv",
            key="download_sportsbook_quotes"
        )

    else:

        st.info(
            "No sportsbook quotes saved for this matchup yet."
        )
# ---------- LINE MOVEMENT TRACKER ----------

st.divider()
st.header("14. Line Movement & Market History")

if "sportsbook_quotes" not in st.session_state:
    st.session_state["sportsbook_quotes"] = []

history = st.session_state["sportsbook_quotes"]

if not history:

    st.info("Save sportsbook quotes to begin tracking movement.")

else:

    history_df = pd.DataFrame(history)

    selected_home = st.selectbox(
        "Select home team",
        sorted(history_df["home_team"].unique()),
        key="movement_home"
    )

    matchup_history = history_df[
        history_df["home_team"] == selected_home
    ].copy()

    selected_away = st.selectbox(
        "Select away team",
        sorted(matchup_history["away_team"].unique()),
        key="movement_away"
    )

    matchup_history = matchup_history[
        matchup_history["away_team"] == selected_away
    ].copy()

    matchup_history["date"] = pd.to_datetime(
        matchup_history["date"]
    )

    matchup_history = matchup_history.sort_values(
        "date"
    )

    st.subheader("Recorded Market History")

    st.dataframe(
        matchup_history[
            [
                "date",
                "sportsbook",
                "home_spread",
                "home_odds",
                "away_odds",
                "total",
                "over_odds",
                "under_odds"
            ]
        ],
        use_container_width=True,
        hide_index=True
    )

    movement_rows = []

    for book, group in matchup_history.groupby(
        "sportsbook"
    ):

        group = group.sort_values("date")

        first = group.iloc[0]
        latest = group.iloc[-1]

        movement_rows.append({
            "Sportsbook": book,
            "Opening spread": first["home_spread"],
            "Latest spread": latest["home_spread"],
            "Spread movement": (
                latest["home_spread"]
                - first["home_spread"]
            ),
            "Opening total": first["total"],
            "Latest total": latest["total"],
            "Total movement": (
                latest["total"] - first["total"]
            ),
            "Quotes recorded": len(group)
        })

    movement_df = pd.DataFrame(movement_rows)

    st.subheader("Opening vs Latest Lines")

    st.dataframe(
        movement_df,
        use_container_width=True,
        hide_index=True
    )

    st.subheader("Spread Movement")

    st.bar_chart(
        movement_df.set_index("Sportsbook")[
            "Spread movement"
        ]
    )

    st.subheader("Total Movement")

    st.bar_chart(
        movement_df.set_index("Sportsbook")[
            "Total movement"
        ]
    )

    st.download_button(
        "EXPORT COMPLETE LINE HISTORY",
        matchup_history.to_csv(index=False),
        file_name="cbb_line_history.csv",
        mime="text/csv",
        key="export_line_history"
    )

    st.caption(
        "Movement is calculated from the first and latest "
        "quotes recorded in this session. It is not necessarily "
        "the sportsbook's true opening line."
    )








