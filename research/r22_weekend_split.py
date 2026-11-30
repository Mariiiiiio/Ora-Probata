"""R22: the live weekend fade (first hourly close 2.5% from Friday's close, Sat 12:00 - Sun 17:00 New York; target half
way back, stop at 3x the move, out Monday 09:00) on all Pionex stock perps (design 21 + the 88 others), split by facts
known at the trigger: how many perps already triggered that weekend in the same direction (a market-wide move), the
size of the move, its direction, Saturday or Sunday, and BTC's move since Friday's US close.
Usage: python research/r22_weekend_split.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
NY, COST = "America/New_York", 0.0016
H = {**pd.read_pickle(D / "pionex_60M.pkl"), **pd.read_pickle(D / "pionex_60M_more.pkl")}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us.pkl")}
B = pd.read_pickle(D / "crypto_1h.pkl")["BTC"]
B.index = B.index.tz_convert(NY) if B.index.tz is not None else B.index.tz_localize("UTC").tz_convert(NY)
rows = []
for s, f in H.items():
    if not s.endswith("X_USDT_PERP"):
        continue
    t = s[:-11]
    if t not in Y or len(f) < 200:
        continue
    f = f.copy(); f.index = f.index.tz_convert(NY)
    y = Y[t][Y[t].index >= f.index[0].tz_localize(None).normalize()]
    days = list(y.index)
    for prev, day in zip(days[:-1], days[1:]):
        if (day - prev).days <= 1:
            continue
        c_fri = float(y.Close.loc[prev])
        d0 = pd.Timestamp(day).tz_localize(NY)
        w0, w1, out = d0 - pd.Timedelta(hours=36), d0 - pd.Timedelta(hours=7), d0 + pd.Timedelta(hours=9)
        bars = f[(f.index >= w0 - pd.Timedelta(hours=1)) & (f.index < out)]
        if len(bars) < 20:
            continue
        ends = bars.index + pd.Timedelta(hours=1)
        cand = [k for k in range(len(bars)) if ends[k] <= w1 and abs(bars.Close.iloc[k] / c_fri - 1) >= 0.025]
        if not cand:
            continue
        k = cand[0]; e = float(bars.Close.iloc[k]); side = -1 if e > c_fri else 1; move = e - c_fri
        tp, sl = e - 0.5 * move, e + 2.0 * move
        px, why = float(bars.Close.iloc[-1]), "time"
        for m in range(k + 1, len(bars)):
            hi, lo = bars.High.iloc[m], bars.Low.iloc[m]
            if (side < 0 and hi >= sl) or (side > 0 and lo <= sl):
                px, why = sl, "stop"; break
            if (side < 0 and lo <= tp) or (side > 0 and hi >= tp):
                px, why = tp, "tp"; break
        fri_close = pd.Timestamp(prev).tz_localize(NY) + pd.Timedelta(hours=16)
        b0 = B.Close[B.index <= fri_close]
        b1 = B.Close[B.index <= ends[k]]
        rows.append({"t": t, "day": day, "trig_at": ends[k], "w": e / c_fri - 1, "ret": side * (px / e - 1) - COST, "why": why,
                     "btc": float(b1.iloc[-1] / b0.iloc[-1] - 1) if len(b0) and len(b1) else np.nan})
R = pd.DataFrame(rows).sort_values("trig_at")
# breadth known at the trigger: perps that triggered earlier the same weekend, in the same / other direction
R["same_before"] = [((R.day == r.day) & (R.trig_at < r.trig_at) & (np.sign(R.w) == np.sign(r.w))).sum() for r in R.itertuples()]
R["sat"] = R.trig_at.dt.dayofweek == 5
R["up"] = R.w > 0
R["btc_with"] = np.sign(R.btc) == np.sign(R.w)  # BTC moved the same way since Friday's close
pd.set_option("display.width", 200)


def show(name, key):
    g = R.groupby(key)
    out = g.ret.agg(["size", "mean"]).join(g.day.nunique().rename("weekends"))
    out["win"] = g.ret.apply(lambda x: (x > 0).mean())
    out["t_wk"] = g.apply(lambda x: (lambda m: m.mean() / (m.std(ddof=1) / np.sqrt(len(m))) if len(m) > 2 else np.nan)(x.groupby("day").ret.mean()))
    print(f"\n{name}:\n{out.round(4).to_string()}")


print("all:", len(R), "weekends", R.day.nunique(), "avg", round(R.ret.mean(), 4), "win", round((R.ret > 0).mean(), 3))
show("triggered before it, same direction", pd.cut(R.same_before, [-1, 0, 2, 5, 99], labels=["0", "1-2", "3-5", "6+"]))
show("move size", pd.cut(R.w.abs(), [0.025, 0.035, 0.05, 1], labels=["2.5-3.5%", "3.5-5%", "5%+"]))
show("direction (faded up-move = short)", "up")
show("Saturday trigger", "sat")
show("BTC moved the same way", "btc_with")
R["half"] = np.where(R.day < R.day.sort_values().iloc[len(R) // 2], "h1", "h2")
print("\nhalves:", R.groupby("half").ret.agg(["size", "mean"]).round(4).to_dict("index"))
R.to_pickle(D / "r22.pkl")
