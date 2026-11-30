"""R21: earnings-gap trades (r11c rule: entry at the reaction day's open, 15 sessions, 2.5 ATR stop) split by facts
known at that open: gap in ATR units, the 20-day run-up before the report, distance to the 52-week high, SPY above its
200-day, SPY's own gap that morning, report time (after the close / before the open). Halves 2013-19 / 2020-26.
Usage: python research/r21_pead_grade.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
Y = pd.read_pickle(D / "us.pkl")
spy = Y["SPY"]
spy_up = spy.Close > spy.Close.rolling(200).mean()
COST, FUND = 0.0016, 0.05 / 252


def atr(f, n=14):
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


rows = []
for t, e in E.items():
    if t not in Y or t in ("SPY", "QQQ"):
        continue
    f = Y[t]
    idx, a = f.index, atr(f)
    lo, cl, op = f.Low.to_numpy(), f.Close.to_numpy(), f.Open.to_numpy()
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        amc = local.hour >= 16
        fd = (later[0] if len(later) else None) if amc else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 16 >= len(idx):
            continue
        o = op[k]
        gap = o / cl[k - 1] - 1
        up = cl[k - 1] > cl[k - 60:k].mean()
        if not ((gap >= 0.07 and up) or gap >= 0.10):
            continue
        sl = o - 2.5 * float(a.iloc[k - 1])
        px = cl[k + 14]
        for j in range(k, k + 15):
            if j > k and op[j] <= sl:
                px = op[j]; break
            if lo[j] <= sl:
                px = sl; break
        sk = spy.index.get_indexer([fd])[0]
        rows.append({"t": t, "day": fd, "ret": px / o - 1 - COST - FUND * 15, "gap": gap, "gap_atr": gap / (float(a.iloc[k - 1]) / cl[k - 1]),
                     "run20": cl[k - 1] / cl[k - 21] - 1, "hi52": cl[k - 1] / f.Close.iloc[max(k - 252, 0):k].max() - 1,
                     "spy_up": bool(spy_up.iloc[sk - 1]) if sk > 0 else np.nan,
                     "spy_gap": spy.Open.iloc[sk] / spy.Close.iloc[sk - 1] - 1 if sk > 0 else np.nan, "amc": amc,
                     "atrp": float(a.iloc[k - 1]) / cl[k - 1]})
T = pd.DataFrame(rows)
T["half"] = np.where(T.day < "2020-01-01", "2013-19", "2020-26")
pd.set_option("display.width", 200)
print("events", len(T), "avg", round(T.ret.mean(), 4), T.groupby("half").ret.agg(["size", "mean"]).round(4).to_dict("index"))
for k in ("gap", "gap_atr", "run20", "hi52", "spy_gap", "atrp"):
    q = pd.qcut(T[k], 3, labels=["低", "中", "高"])
    g = T.groupby([q, "half"], observed=True).ret.mean().unstack().round(4)
    g["n"] = T.groupby(q, observed=True).size()
    g["all"] = T.groupby(q, observed=True).ret.mean().round(4)
    g["range"] = T.groupby(q, observed=True)[k].agg(lambda x: f"{x.min():.3f}..{x.max():.3f}")
    print(f"\n{k}:\n{g.to_string()}")
for k in ("spy_up", "amc"):
    g = T.groupby([k, "half"]).ret.agg(["mean", "size"]).unstack().round(4)
    print(f"\n{k}:\n{g.to_string()}")
T.to_pickle(D / "r21.pkl")
