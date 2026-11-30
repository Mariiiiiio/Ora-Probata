"""R11: after an earnings report, does the reaction continue (drift) or fade? 17 Pionex stocks, 2020-2026, Yahoo daily.
Reaction = the first session's open vs the last close before the report (after-close reports react the next morning;
pre-open reports the same day). Then: that session's open->close, and open -> close k sessions later, in the direction of
the reaction. Pionex perps trade through the report, so the open is reachable (and earlier: research/r11b).
Usage: python research/r11_earnings.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
Y = pd.read_pickle(D / "us.pkl")
spy = Y["SPY"]
rows = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]
    idx = f.index
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        # first session that trades on the news: next day for reports at/after 16:00, same day for pre-open ones
        first_day = idx[idx > day][0] if local.hour >= 16 else (day if day in idx else idx[idx > day][0]) if (idx > day).any() or day in idx else None
        if first_day is None or first_day not in idx:
            continue
        k = idx.get_loc(first_day)
        if k < 1 or k + 20 >= len(idx):
            continue
        prev_c, o, c0 = f.Close.iloc[k - 1], f.Open.iloc[k], f.Close.iloc[k]
        gap = o / prev_c - 1
        s = np.sign(gap)
        sp = spy.reindex(idx)
        row = {"t": t, "day": first_day, "gap": gap, "day0": s * (c0 / o - 1), "spy_gap": sp.Open.iloc[k] / sp.Close.iloc[k - 1] - 1}
        for h in (1, 5, 10, 20):
            row[f"d{h}"] = s * (f.Close.iloc[k + h - 1] / o - 1)  # open of the reaction day -> close h sessions later
            row[f"x{h}"] = row[f"d{h}"] - s * (sp.Close.iloc[k + h - 1] / sp.Open.iloc[k] - 1)  # minus SPY over the same window
        rows.append(row)
T = pd.DataFrame(rows)
T["abs_gap"] = T.gap.abs()
pd.set_option("display.width", 220)
print("events:", len(T), "stocks:", T.t.nunique(), T.day.min().date(), "..", T.day.max().date())
cols = ["day0", "d1", "d5", "d10", "d20", "x5", "x20"]
for lo, hi in ((0, 0.03), (0.03, 0.07), (0.07, 0.15), (0.15, 9)):
    g = T[(T.abs_gap >= lo) & (T.abs_gap < hi)]
    if len(g) < 5:
        continue
    st = {k: f"{g[k].mean():+.4f} (t {g[k].mean() / (g[k].std(ddof=1) / np.sqrt(len(g))):+.1f})" for k in cols}
    print(f"|gap| {lo:.0%}-{hi:.0%}: n={len(g)} ", st)
for nm, g in (("gap up", T[T.gap > 0.03]), ("gap down", T[T.gap < -0.03])):
    print(nm, len(g), {k: round(float(g[k].mean()), 4) for k in cols}, "win d5", round(float((g.d5 > 0).mean()), 3))
mid = T.day.sort_values().iloc[len(T) // 2]
for nm, g in (("first half", T[(T.day < mid) & (T.abs_gap >= 0.03)]), ("second half", T[(T.day >= mid) & (T.abs_gap >= 0.03)])):
    print(nm, len(g), {k: round(float(g[k].mean()), 4) for k in cols})
T.to_pickle(D / "r11.pkl")
