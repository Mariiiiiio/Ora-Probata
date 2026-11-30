"""R21d: earnings gap-ups over the last ~2 years (Yahoo hourly bars, 09:30-aligned): the official open vs the price at
10:30 (first hourly close) and 11:30, and the 15-session trade from each. Is waiting past the opening rush better?
Usage: python research/r21d_pead_intraday.py"""
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")
D = Path(__file__).parent / "data"
NY = "America/New_York"
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us_pionex_long.pkl"), **pd.read_pickle(D / "us.pkl")}
E = {**pd.read_pickle(D / "earnings.pkl"), **pd.read_pickle(D / "earnings_pionex.pkl")}
start = pd.Timestamp.now() - pd.Timedelta(days=700)
ev = []
for t, e in E.items():
    f = Y.get(t)
    if f is None:
        continue
    idx = f.index
    for ts in e.index:
        local = ts.tz_convert(NY)
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None or fd < start:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 15 >= len(idx):
            continue
        o, c0 = float(f.Open.iloc[k]), float(f.Close.iloc[k - 1])
        gap = o / c0 - 1
        if (gap >= 0.07 and c0 > f.Close.iloc[k - 60:k].mean()) or gap >= 0.10:
            ev.append((t, fd, o, float(f.Close.iloc[k + 14]), gap))
ev = list({(t, d): (t, d, o, x, g) for t, d, o, x, g in ev}.values())
print("events:", len(ev), "names:", len({x[0] for x in ev}), flush=True)
cache = D / "us_1h_pead.pkl"
if cache.exists():
    HH = pd.read_pickle(cache)
else:
    names = sorted({x[0] for x in ev})
    df = yf.download(names, period="730d", interval="1h", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    HH = {t: df[t].dropna(subset=["Close"]) for t in names if t in df.columns.get_level_values(0)}
    pd.to_pickle(HH, cache)
rows = []
for t, d, o, out, gap in ev:
    h = HH.get(t)
    if h is None or h.empty:
        continue
    h = h.tz_convert(NY) if h.index.tz is not None else h.tz_localize("UTC").tz_convert(NY)
    day = h[h.index.normalize().tz_localize(None) == d]
    if len(day) < 3:
        continue
    o_h = float(day.Open.iloc[0])  # the 09:30 bar's open (Yahoo's daily open may differ slightly)
    p1030, p1130 = float(day.Close.iloc[0]), float(day.Close.iloc[1])
    rows.append({"t": t, "day": d, "gap": gap, "from_open": out / o_h - 1, "at_1030": p1030 / o_h - 1, "from_1030": out / p1030 - 1,
                 "at_1130": p1130 / o_h - 1, "from_1130": out / p1130 - 1})
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print("events with hourly bars:", len(T), "names", T.t.nunique(), T.day.min().date(), "..", T.day.max().date())
print(T[["from_open", "at_1030", "from_1030", "at_1130", "from_1130"]].agg(["mean", "median"]).round(4).to_string())
d = T.from_1030 - T.from_open
print(f"10:30 entry minus open entry: mean {d.mean():+.4f}, t {d.mean() / (d.std(ddof=1) / np.sqrt(len(d))):.2f}, "
      f"better in {(d > 0).mean():.0%} | first hour below the open in {(T.at_1030 < 0).mean():.0%}")
half = T.day.sort_values().iloc[len(T) // 2]
print("by half:", {h: round(float((g.from_1030 - g.from_open).mean()), 4) for h, g in T.groupby(T.day >= half)})
