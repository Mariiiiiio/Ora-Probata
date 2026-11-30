"""R11c: the earnings-gap continuation as a trade. Entry at the reaction day's open (gap up after a report), exits after
H sessions at the close, with optional stops (k ATR under the entry, or the reaction day's low) checked on daily lows.
Events: gap >= 7% with the stock above its 60-day average, or any gap >= 10%. 100 US stocks, 2013-2026.
Usage: python research/r11c_pead_trade.py"""
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
Y = pd.read_pickle(D / "us.pkl")
COST, FUND = 0.0016, 0.05 / 252


def atr(f, n=14):
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


ev = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]
    idx, a = f.index, atr(f)
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 25 >= len(idx):
            continue
        o = float(f.Open.iloc[k])
        gap = o / f.Close.iloc[k - 1] - 1
        up = f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()
        if (gap >= 0.07 and up) or gap >= 0.10:
            ev.append({"t": t, "f": f, "k": k, "o": o, "atr": float(a.iloc[k - 1]), "gap": gap, "day": fd})
print("events", len(ev))
rows = []
for H, stop in itertools.product((5, 10, 15, 20), (None, 1.5, 2.5, 4.0, "low")):
    rets = []
    for x in ev:
        f, k, o = x["f"], x["k"], x["o"]
        lo, cl, op = f.Low.to_numpy(), f.Close.to_numpy(), f.Open.to_numpy()
        sl = (f.Low.iloc[k] if stop == "low" else o - stop * x["atr"]) if stop else None
        px, why = cl[k + H - 1], "time"
        for j in range(k, k + H):
            if sl is not None and j > k and op[j] <= sl:  # gap through the stop: out at the open
                px, why = op[j], "stop"; break
            if sl is not None and lo[j] <= sl and not (stop == "low" and j == k):
                px, why = sl, "stop"; break
        rets.append({"ret": px / o - 1 - COST - FUND * H, "why": why, "day": x["day"]})
    R = pd.DataFrame(rets)
    mid = R.day.sort_values().iloc[len(R) // 2]
    rows.append({"hold": H, "stop": stop, "n": len(R), "avg": R.ret.mean(), "med": R.ret.median(), "win": (R.ret > 0).mean(),
                 "t": R.ret.mean() / (R.ret.std(ddof=1) / np.sqrt(len(R))), "worst": R.ret.min(), "stops": (R.why == "stop").mean(),
                 "h1": R[R.day < mid].ret.mean(), "h2": R[R.day >= mid].ret.mean(), "per_day": R.ret.mean() / H})
pd.set_option("display.width", 220)
print(pd.DataFrame(rows).round(4).to_string(index=False))
