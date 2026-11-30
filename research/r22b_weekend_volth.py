"""R22b: the weekend fade's trigger in units of the stock's own volatility. Live rule: first hourly close 2.5% from
Friday's close (Sat 12:00 - Sun 17:00 New York), target half way back, stop at 3x the move, out Monday 09:00. Variants:
the trigger as k x the 20-day ATR% (as of Friday), or the larger of 2.5% and k x ATR%. All Pionex stock perps.
Usage: python research/r22b_weekend_volth.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
NY, COST = "America/New_York", 0.0016
H = {**pd.read_pickle(D / "pionex_60M.pkl"), **pd.read_pickle(D / "pionex_60M_more.pkl")}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us.pkl")}


def atrp(f, n=20):
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean() / f.Close


events = []
for s, f in H.items():
    if not s.endswith("X_USDT_PERP") or s[:-11] not in Y or len(f) < 200:
        continue
    t = s[:-11]
    f = f.copy(); f.index = f.index.tz_convert(NY)
    y = Y[t][Y[t].index >= f.index[0].tz_localize(None).normalize() - pd.Timedelta(days=60)]
    ap = atrp(y)
    days = list(y.index)
    for prev, day in zip(days[:-1], days[1:]):
        if (day - prev).days <= 1 or prev < f.index[0].tz_localize(None).normalize() or not np.isfinite(ap.get(prev, np.nan)):
            continue
        d0 = pd.Timestamp(day).tz_localize(NY)
        bars = f[(f.index >= d0 - pd.Timedelta(hours=37)) & (f.index < d0 + pd.Timedelta(hours=9))]
        if len(bars) >= 20:
            events.append((t, day, float(y.Close.loc[prev]), float(ap.loc[prev]), bars, d0 - pd.Timedelta(hours=7)))


def run(th_fn):
    rows = []
    for t, day, c_fri, a, bars, w1 in events:
        th = th_fn(a)
        ends = bars.index + pd.Timedelta(hours=1)
        cand = [k for k in range(len(bars)) if ends[k] <= w1 and abs(bars.Close.iloc[k] / c_fri - 1) >= th]
        if not cand:
            continue
        k = cand[0]; e = float(bars.Close.iloc[k]); side = -1 if e > c_fri else 1; move = e - c_fri
        tp, sl = e - 0.5 * move, e + 2.0 * move
        px = float(bars.Close.iloc[-1])
        for m in range(k + 1, len(bars)):
            hi, lo = bars.High.iloc[m], bars.Low.iloc[m]
            if (side < 0 and hi >= sl) or (side > 0 and lo <= sl):
                px = sl; break
            if (side < 0 and lo <= tp) or (side > 0 and hi >= tp):
                px = tp; break
        ret = side * (px / e - 1) - COST
        rows.append({"day": day, "ret": ret, "R": ret / (2 * abs(move) / e)})
    R = pd.DataFrame(rows)
    m = R.groupby("day").ret.mean()
    half = R.day.sort_values().iloc[len(R) // 2]
    return {"n": len(R), "weekends": R.day.nunique(), "avg": R.ret.mean(), "avg_R": R.R.mean(), "win": (R.ret > 0).mean(),
            "t_wk": m.mean() / (m.std(ddof=1) / np.sqrt(len(m))), "h1": R[R.day < half].ret.mean(), "h2": R[R.day >= half].ret.mean(),
            "R_h1": R[R.day < half].R.mean(), "R_h2": R[R.day >= half].R.mean()}


rows = [{"rule": "2.5%（現行）", **run(lambda a: 0.025)}]
for k in (0.75, 1.0, 1.25, 1.5):
    rows.append({"rule": f"{k} x ATR%", **run(lambda a, k=k: k * a)})
    rows.append({"rule": f"max(2.5%, {k} x ATR%)", **run(lambda a, k=k: max(0.025, k * a))})
pd.set_option("display.width", 220)
print("events (stock-weekends):", len(events))
print(pd.DataFrame(rows).round(4).to_string(index=False))
