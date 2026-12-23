# CBB Trading Desk

Streamlit app for pricing college basketball spreads and totals.

    pip install -r requirements.txt
    streamlit run app.py

Sections 6-10 need `CBBD_API_KEY` in Streamlit secrets. Section 11B does not.

| File | Purpose |
| --- | --- |
| `app.py` | The app |
| `cbb_model.py` | Walk-forward ratings and score projections |
| `backtest.py` | Tests the model on past seasons, rebuilds `priors.json` |
| `daily.py` | Daily screen: flags gaps to current lines, logs and grades paper bets |
| `lineups.py` | Adjusts margins for missing regulars |
| `picks.csv` | The paper-bet log, updated by the scheduled GitHub job |
| `team_ids.json` | Matches the API's team ids to ESPN's |
| `priors.json` | Preseason ratings for the current season |

The scheduled job (`.github/workflows/daily-screen.yml`) needs a repository
secret named `CBBD_API_KEY` under Settings > Secrets and variables > Actions.

Each new season, once teams have played their first game, run
`python backtest.py --season 2028 --write-priors`.
