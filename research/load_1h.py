"""Yahoo hourly candles (last ~730 days) for the 20 streamed coins -> research/data/crypto_1h.pkl"""
from pathlib import Path
import pandas as pd, yfinance as yf
NOW = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK", "AVAX", "DOT", "LTC", "BCH", "TRX", "SUI", "HYPE", "UNI", "XMR", "ZEC", "NEAR", "ICP"]
ALIAS = {"SUI": "SUI20947-USD", "HYPE": "HYPE32196-USD", "UNI": "UNI7083-USD"}
out = {}
for c in NOW:
    t = ALIAS.get(c, f"{c}-USD")
    f = yf.download(t, period="730d", interval="1h", auto_adjust=True, progress=False)
    if f is None or f.empty:
        continue
    if isinstance(f.columns, pd.MultiIndex):
        f.columns = f.columns.get_level_values(0)
    f = f[["Open", "High", "Low", "Close", "Volume"]].dropna()
    f.index = pd.to_datetime(f.index, utc=True)
    out[c] = f
    print(c, len(f), f.index[0], flush=True)
pd.to_pickle(out, Path(__file__).parent / "data" / "crypto_1h.pkl")
