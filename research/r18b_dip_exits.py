"""R18b: exits for the crypto dip (RSI(2) < 5 above the 200-day, BTC above its own; score >= 1 as live): first close
above the 5-day average (live), above the prior day's high, above the 10-day average, RSI(2) above 70; all with the
10-day limit. 58 coins 2017-2026 by half. Usage: python research/r18b_dip_exits.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up, br2 = btc > btc.rolling(200).mean(), rsi(btc, 2)
FEE, FUND = 0.0007, 0.10 / 365
EXITS = ("ma5", "prior_high", "ma10", "rsi70")
rows = []
for k, f in cr.items():
    c = f.Close
    cl, h = c.to_numpy(float), f.High.to_numpy(float)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(f.index).ffill().fillna(False)
    sig = {"ma5": (c > c.rolling(5).mean()).to_numpy(), "ma10": (c > c.rolling(10).mean()).to_numpy(), "rsi70": (rsi(c, 2) > 70).to_numpy(),
           "prior_high": np.r_[False, cl[1:] > h[:-1]]}
    n, nxt = len(cl), 0
    for i in np.flatnonzero((first(cond) & (sc >= 1)).to_numpy()):
        if i < nxt or i >= n - 11:
            continue
        row = {"t": f.index[i], "score": int(sc.iloc[i])}
        for ex in EXITS:
            j = next((m for m in range(i + 1, i + 11) if sig[ex][m]), i + 10)
            row[ex], row[f"h_{ex}"] = cl[j] / cl[i] - 1 - 2 * FEE - FUND * (j - i), j - i
        nxt = i + row["h_ma5"] + 1
        rows.append(row)
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
print("n", len(T))
print("avg per trade:\n", T.groupby("half")[list(EXITS)].mean().round(4).to_string())
print("per day held:\n", pd.DataFrame({ex: T.groupby("half")[ex].sum() / T.groupby("half")[f"h_{ex}"].sum() for ex in EXITS}).round(5).to_string())
print("win:\n", T.groupby("half")[list(EXITS)].agg(lambda x: (x > 0).mean()).round(3).to_string())
