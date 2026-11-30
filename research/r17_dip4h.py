"""R17: a faster crypto dip? RSI(2) on 4-hour bars (hourly Yahoo, last ~2 years, 20 coins), above the daily 200-day,
BTC above its daily 200-day; out at the first 4h close above the 4h 5-bar average, or after 30 bars. Compared with
the daily dip over the same 2 years."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402
D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "crypto_1h.pkl"); DY = pd.read_pickle(D / "crypto.pkl")
btc = DY["BTC"].Close; up = btc > btc.rolling(200).mean()
res = {}
for th in (5, 10):
    rows = []
    for c, h in H.items():
        f = h.resample("4h").agg({"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}).dropna()
        d = DY[c].Close
        ma200 = d.rolling(200).mean()
        day = f.index.tz_localize(None).normalize() - pd.Timedelta(days=1)  # completed daily bar
        above = pd.Series((d.reindex(day).to_numpy() > ma200.reindex(day).to_numpy()), f.index)
        reg = pd.Series(up.reindex(day).fillna(False).to_numpy(), f.index)
        cond = (rsi(f.Close, 2) < th) & above & reg
        ts = simulate(f, first(cond).to_numpy(), 1, (f.Close > f.Close.rolling(5).mean()).to_numpy(), atr(f).to_numpy(), max_hold=30, fee=0.0007, fund=0.10 / 365 / 6)
        rows += [t["ret"] for t in ts]
    r = np.array(rows)
    res[f"4h RSI2<{th}"] = {"n": len(r), "avg": r.mean(), "med": np.median(r), "win": (r > 0).mean(), "t": r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))}
rows = []
for c in H:
    f = DY[c][DY[c].index >= "2024-10-27"]
    full = DY[c]
    cl = full.Close
    cond = ((cl > cl.rolling(200).mean()) & (rsi(cl, 2) < 5) & up.reindex(full.index).ffill().fillna(False))
    ts = simulate(full, first(cond).to_numpy(), 1, (cl > cl.rolling(5).mean()).to_numpy(), atr(full).to_numpy(), max_hold=10, fee=0.0007, fund=0.10 / 365)
    rows += [t["ret"] for t in ts if t["t"] >= pd.Timestamp("2024-10-27")]
r = np.array(rows)
res["daily RSI2<5 (same 2 years)"] = {"n": len(r), "avg": r.mean(), "med": np.median(r), "win": (r > 0).mean(), "t": r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))}
print(pd.DataFrame(res).T.round(4).to_string())
