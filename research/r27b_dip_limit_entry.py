"""R27b: crypto dip entry, market at the signal close vs a limit k ATR under it resting 3 days (72 hours), on daily bars
2017-2026 (r9 only had 2 years of hourly bars). Score >= 1 dips, out at the first close above the 5-day or 10 days.
Per signal (misses count 0) and per fill, by half and by score. Usage: python research/r27b_dip_limit_entry.py"""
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
rows = []
for k, f in cr.items():
    c = f.Close
    o, l, cl = f.Open.to_numpy(float), f.Low.to_numpy(float), c.to_numpy(float)
    a = atr(f).to_numpy()
    ma5 = c.rolling(5).mean().to_numpy()
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(f.index).ffill().fillna(False)
    n, nxt = len(cl), 0
    for i in np.flatnonzero((first(cond) & (sc >= 1)).to_numpy()):
        if i < nxt or i >= n - 14:
            continue
        row = {"t": f.index[i], "score": int(sc.iloc[i])}
        j0 = next((m for m in range(i + 1, i + 11) if cl[m] > ma5[m]), i + 10)  # the close-entry trade's exit
        row["close"] = cl[j0] / cl[i] - 1 - 2 * FEE - FUND * (j0 - i)
        for kk in (0.25, 0.5, 1.0):
            want = cl[i] - kk * a[i]
            fill = next((m for m in range(i + 1, i + 4) if l[m] <= want), None)
            if fill is None or fill > j0:  # never filled, or only after the plan already ended
                row[f"L{kk}"] = np.nan
                continue
            px = min(o[fill], want)
            j = fill if cl[fill] > ma5[fill] else next((m for m in range(fill + 1, i + 11) if cl[m] > ma5[m]), i + 10)
            row[f"L{kk}"] = cl[j] / px - 1 - 2 * FEE - FUND * (j - fill)
        nxt = j0 + 1
        rows.append(row)
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
for nm, g in [("all", T)] + list(T.groupby("half")) + [(f"score {s}", g) for s, g in T.groupby(T.score.clip(upper=2))]:
    out = {"n": len(g), "close": round(g.close.mean(), 4)}
    for kk in (0.25, 0.5, 1.0):
        x = g[f"L{kk}"]
        out[f"L{kk} fill"] = round(x.notna().mean(), 3)
        out[f"L{kk} per_fill"] = round(x.mean(), 4)
        out[f"L{kk} per_signal"] = round(x.fillna(0).mean(), 4)
    print(nm, out)
print("\nby grade x half (per signal): close vs limit 0.25 / 0.5")
T["grade"] = np.where(T.score >= 2, "A", "B")
print(T.groupby(["grade", "half"]).agg(n=("close", "size"), close=("close", "mean"), L25=("L0.25", lambda x: x.fillna(0).mean()),
                                       L50=("L0.5", lambda x: x.fillna(0).mean()), fill50=("L0.5", lambda x: x.notna().mean())).round(4).to_string())
