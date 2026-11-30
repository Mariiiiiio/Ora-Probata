"""R11b: post-earnings drift on 100 large US stocks (Yahoo earnings dates, ~10 years each), by direction and gap size,
by halves, net of costs, as the trade the app could offer: enter at the reaction day's open in the gap direction,
hold k sessions. Usage: python research/r11b_pead.py"""
from pathlib import Path
import numpy as np, pandas as pd
import importlib.util, sys
spec = importlib.util.spec_from_file_location("r11", Path(__file__).parent / "r11_earnings.py")
D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
Y = pd.read_pickle(D / "us.pkl")
spy = Y["SPY"]
COST = 0.0016
rows = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]
    idx = f.index
    sp = spy.reindex(idx)
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        first_day = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if first_day is None:
            continue
        k = idx.get_loc(first_day)
        if k < 60 or k + 20 >= len(idx):
            continue
        prev_c, o = f.Close.iloc[k - 1], f.Open.iloc[k]
        gap = o / prev_c - 1
        s = np.sign(gap)
        trend = f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()  # above its 60-day average before the report
        row = {"t": t, "day": first_day, "gap": gap, "trend_up": bool(trend)}
        for h in (1, 3, 5, 10, 20):
            row[f"d{h}"] = s * (f.Close.iloc[k + h - 1] / o - 1) - COST
            row[f"x{h}"] = row[f"d{h}"] + COST - s * (sp.Close.iloc[k + h - 1] / sp.Open.iloc[k] - 1)
        rows.append(row)
T = pd.DataFrame(rows).dropna()
pd.set_option("display.width", 230)
print("events", len(T), "stocks", T.t.nunique(), T.day.min().date(), "..", T.day.max().date())
cols = ["d1", "d3", "d5", "d10", "d20", "x5", "x10", "x20"]
def show(nm, g):
    print(f"{nm:<22} n={len(g):4d} " + " ".join(f"{k} {g[k].mean():+.4f}({g[k].mean() / (g[k].std(ddof=1) / np.sqrt(len(g))):+.1f})" for k in cols) + f" win10 {(g.d10 > 0).mean():.2f}")
for lo, hi in ((0.0, 0.03), (0.03, 0.05), (0.05, 0.07), (0.07, 0.10), (0.10, 0.15), (0.15, 9)):
    show(f"up {lo:.0%}-{hi:.0%}", T[(T.gap >= lo) & (T.gap < hi)])
    show(f"down {lo:.0%}-{hi:.0%}", T[(-T.gap >= lo) & (-T.gap < hi)])
mid = T.day.sort_values().iloc[len(T) // 2]
for nm, g in (("up≥7% first half", T[(T.gap >= 0.07) & (T.day < mid)]), ("up≥7% second half", T[(T.gap >= 0.07) & (T.day >= mid)]),
              ("down≤-7% first half", T[(T.gap <= -0.07) & (T.day < mid)]), ("down≤-7% second half", T[(T.gap <= -0.07) & (T.day >= mid)]),
              ("up≥7% & trend up", T[(T.gap >= 0.07) & T.trend_up]), ("up≥7% & trend down", T[(T.gap >= 0.07) & ~T.trend_up]),
              ("down≤-7% & trend down", T[(T.gap <= -0.07) & ~T.trend_up]), ("down≤-7% & trend up", T[(T.gap <= -0.07) & T.trend_up])):
    show(nm, g)
print("midpoint", mid.date())
T.to_pickle(D / "r11b.pkl")
