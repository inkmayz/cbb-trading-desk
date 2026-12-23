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
    5.0, 25.0, 16.0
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
    "League average efficiency (scoring baseline)",
    value=107.0
)

if st.button("GENERATE INDEPENDENT MARKET", type="primary"):

    adjustment = 0 if neutral else home_advantage

    projected_home = (
        pace * (home_offense + away_defense - league_average) / 100
        + adjustment / 2
    )

    projected_away = (
        pace * (away_offense + home_defense - league_average) / 100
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

    response = requests.get(
        "https://api.collegebasketballdata.com/games",
        headers={
            "Authorization": f"Bearer {key}"
        },
        params={
            "season": season,
            "seasonType": "regular"
        },
        timeout=60
    )

    response.raise_for_status()

    return response.json()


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
# ---------- INDEPENDENT SPORTSBOOK PRICING ENGINE ----------

import math

st.divider()
st.header("11. Independent Market Maker")

st.caption(
    "Proprietary research prices derived from adjusted "
    "team efficiency ratings."
)

if "advanced_ratings" not in st.session_state:

    st.warning(
        "First generate your advanced team ratings "
        "in Section 10."
    )

else:

    price_df = st.session_state["advanced_ratings"].copy()

    required_columns = [
        "team",
        "offensiveRating",
        "defensiveRating"
    ]

    if not all(c in price_df.columns for c in required_columns):

        st.error(
            "Required rating columns are missing. "
            "Check the imported API fields."
        )

    else:

        price_df = price_df.dropna(
            subset=required_columns
        )

        team_list = sorted(
            price_df["team"].astype(str).unique()
        )

        st.subheader("Matchup Builder")

        c1, c2 = st.columns(2)

        with c1:
            home_team = st.selectbox(
                "Home Team",
                team_list,
                key="market_home"
            )

        with c2:
            away_options = [
                t for t in team_list
                if t != home_team
            ]

            away_team = st.selectbox(
                "Away Team",
                away_options,
                key="market_away"
            )

        c1, c2, c3 = st.columns(3)

        with c1:
            possessions = st.number_input(
                "Projected possessions",
                50.0, 90.0, 68.0, 0.5
            )

        with c2:
            home_court = st.number_input(
                "Home court advantage (points)",
                0.0, 8.0, 2.5, 0.5
            )

        with c3:
            margin_sd = st.number_input(
                "Margin standard deviation",
                5.0, 20.0, 11.0, 0.5
            )

        total_sd = st.number_input(
            "Total standard deviation",
            5.0, 25.0, 16.0, 0.5
        )

        neutral_court = st.checkbox(
            "Neutral court",
            key="market_neutral_court"
        )

        baseline_adj = st.number_input(
            "Scoring baseline adjustment (pts per 100 poss)",
            -5.0, 5.0, -0.9, 0.1,
            help="Average-vs-average matchups score ~0.9 per 100 "
                 "below the ratings' league mean; this keeps totals "
                 "from running high."
        )

        def get_team_rating(name):

            row = price_df[
                price_df["team"].astype(str) == name
            ].iloc[0]

            return (
                float(row["offensiveRating"]),
                float(row["defensiveRating"])
            )

        def cdf(x, mean, sd):

            return 0.5 * (
                1 + math.erf(
                    (x - mean) / (sd * math.sqrt(2))
                )
            )

        def american_price(probability):

            p = max(0.0001, min(0.9999, probability))

            if p >= 0.5:
                return round(-100 * p / (1-p))

            return round(100 * (1-p) / p)

        if st.button(
            "PRICE MATCHUP",
            type="primary"
        ):

            home_off, home_def = get_team_rating(
                home_team
            )

            away_off, away_def = get_team_rating(
                away_team
            )

            hca = 0 if neutral_court else home_court

            # League-average efficiency: offense + opponent defense must be
            # measured against the average, not averaged together (averaging
            # halves every matchup edge and shrinks favorites).
            league_avg = float(
                price_df["offensiveRating"].astype(float).mean()
            ) - baseline_adj

            home_points = (
                possessions *
                (home_off + away_def - league_avg) / 100
                + hca / 2
            )

            away_points = (
                possessions *
                (away_off + home_def - league_avg) / 100
                - hca / 2
            )

            projected_margin = (
                home_points - away_points
            )

            projected_total = (
                home_points + away_points
            )

            home_win = 1 - cdf(
                0, projected_margin, margin_sd
            )

            away_win = 1 - home_win

            st.session_state["last_market"] = {
                "home": home_team,
                "away": away_team,
                "home_points": home_points,
                "away_points": away_points,
                "margin": projected_margin,
                "total": projected_total,
                "home_win": home_win,
                "away_win": away_win
            }

        if "last_market" in st.session_state:

            market = st.session_state["last_market"]

            if (
                market["home"] == home_team
                and market["away"] == away_team
            ):

                st.divider()
                st.subheader("Independent Fair Market")

                a, b, c = st.columns(3)

                a.metric(
                    "Home projection",
                    f'{market["home_points"]:.1f}'
                )

                b.metric(
                    "Away projection",
                    f'{market["away_points"]:.1f}'
                )

                c.metric(
                    "Projected total",
                    f'{market["total"]:.1f}'
                )

                st.subheader("Moneyline")

                a, b = st.columns(2)

                a.metric(
                    home_team,
                    f'{american_price(market["home_win"]):+d}',
                    f'{market["home_win"]:.1%} win probability'
                )

                b.metric(
                    away_team,
                    f'{american_price(market["away_win"]):+d}',
                    f'{market["away_win"]:.1%} win probability'
                )

                st.subheader("Fair Spread")

                st.metric(
                    "Home fair spread",
                    f'{-market["margin"]:+.1f}'
                )

                st.subheader("Fair Game Total")

                st.metric(
                    "Projected total",
                    f'{market["total"]:.1f}'
                )

                st.caption(
                    "These are model estimates, not verified "
                    "market prices. They exclude overtime "
                    "and require calibration against historical games."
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
        value=11.0,
        step=0.5,
        key="spread_market_sd"
    )

    home_cover = 1 - market_cdf(
        -home_line,
        mu,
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
        value=12.5,
        step=0.5,
        key="market_total_sd"
    )

    over_probability = 1 - market_cdf(
        total_line,
        projected_total,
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

        margin_sd = 11.0
        total_sd = 12.5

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
                market["margin"],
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
                market["total"],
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








