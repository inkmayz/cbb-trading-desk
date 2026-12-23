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
| `priors.json` | Preseason ratings for the current season |

Each new season, once teams have played their first game, run
`python backtest.py --season 2028 --write-priors`.
