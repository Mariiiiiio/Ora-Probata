"""R26: after-close earnings reports in the Pionex era: the stock perp trades that evening. When it is already 7%+ above
the official close at 18:00 or 20:00 New York, is buying then better than waiting for the next open? Measured: perp
price at that hour -> next official open, and -> the close 15 sessions later (the plan's exit).
Usage: python research/r26_pead_evening.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
H = {**pd.read_pickle(D / "pionex_60M.pkl"), **pd.read_pickle(D / "pionex_60M_more.pkl")}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us.pkl"), **pd.read_pickle(D / "us_pionex_long.pkl")}
E = {**pd.read_pickle(D / "earnings.pkl"), **pd.read_pickle(D / "earnings_pionex.pkl")}
NY = "America/New_York"
rows = []
for t, e in E.items():
    s, f = f"{t}X_USDT_PERP", Y.get(t)
    h = H.get(s)
    if f is None or h is None:
        continue
    h = h.copy(); h.index = h.index.tz_convert(NY)
    idx = f.index
    for ts in e.index:
        local = ts.tz_convert(NY)
        if local.hour < 16 or local < h.index[0]:
            continue  # after-close reports only, once the perp traded
        day = pd.Timestamp(local.date())
        if day not in idx:
            continue
        k = idx.get_loc(day)
        if k + 16 >= len(idx) or k < 60:
            continue
        c0, o1, c15 = float(f.Close.iloc[k]), float(f.Open.iloc[k + 1]), float(f.Close.iloc[k + 15])
        for hour in (18, 20):
            at = pd.Timestamp(local.date()).tz_localize(NY) + pd.Timedelta(hours=hour)
            bar = h[h.index + pd.Timedelta(hours=1) <= at]
            if not len(bar) or bar.index[-1] < at - pd.Timedelta(hours=2):
                continue
            pe = float(bar.Close.iloc[-1])
            if pe / c0 - 1 >= 0.07:
                rows.append({"t": t, "day": day, "hour": hour, "eve": pe / c0 - 1, "gap": o1 / c0 - 1,
                             "eve_to_open": o1 / pe - 1, "eve_to_15": c15 / pe - 1, "open_to_15": c15 / o1 - 1})
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
if len(T):
    for hour, g in T.groupby("hour"):
        print(f"\n{hour}:00 New York, perp 7%+ above the close: n={len(g)} names={g.t.nunique()}")
        print(g[["eve", "gap", "eve_to_open", "eve_to_15", "open_to_15"]].agg(["mean", "median"]).round(4).to_string())
        print("  opened with a qualifying gap (>= 7%):", round((g.gap >= 0.07).mean(), 2),
              "| evening beat the open (eve_to_15 > open_to_15):", round((g.eve_to_15 > g.open_to_15).mean(), 2))
    print(T.sort_values("day")[["t", "day", "hour", "eve", "gap", "eve_to_open"]].round(3).tail(20).to_string(index=False))
