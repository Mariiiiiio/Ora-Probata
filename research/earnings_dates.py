"""Past earnings dates (with time of day) for the Pionex stock perps from Yahoo -> research/data/earnings.pkl"""
from pathlib import Path
import time
import pandas as pd, yfinance as yf
T = ["AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "TSM", "NFLX", "PLTR", "COIN", "MSTR", "MU", "LITE", "CRCL"]
out = {}
for t in T:
    try:
        e = yf.Ticker(t).get_earnings_dates(limit=24)
    except Exception as ex:
        print(t, "error", str(ex)[:80]); continue
    if e is None or e.empty:
        continue
    e = e[e.index <= pd.Timestamp.now(tz=e.index.tz)]
    out[t] = e
    print(t, len(e), e.index.min(), e.index.max(), flush=True)
    time.sleep(0.5)
pd.to_pickle(out, Path(__file__).parent / "data" / "earnings.pkl")
