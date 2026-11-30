"""R3c: the weekend fade as a trade, hour by hour. Watch each stock perp from Saturday 12:00 to Sunday 17:00 New York;
the first hourly close at least TH away from Friday's official close opens a fade (short a rally, buy a drop) at that
close. Exits: take profit at RET of the way back to Friday's close, stop if the move extends by STOP x the trigger
move, else out at Monday 09:00 (pre-market). Costs 0.16% round trip."""
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "pionex_60M.pkl")
Y = pd.read_pickle(D / "us.pkl")
NY, COST = "America/New_York", 0.0016

events = []
for s, f in H.items():
    if not s.endswith("X_USDT_PERP"):
        continue
    t = s[:-11]
    f = f.copy()
    f.index = f.index.tz_convert(NY)
    y = Y[t][Y[t].index >= f.index[0].tz_localize(None).normalize()]
    days = list(y.index)
    for prev, day in zip(days[:-1], days[1:]):
        if (day - prev).days <= 1:
            continue
        c_fri = float(y.Close.loc[prev])
        d0 = pd.Timestamp(day).tz_localize(NY)
        w0, w1, out = d0 - pd.Timedelta(hours=36), d0 - pd.Timedelta(hours=7), d0 + pd.Timedelta(hours=9)  # Sat 12:00 .. Sun 17:00 (bar ends)
        bars = f[(f.index >= w0 - pd.Timedelta(hours=1)) & (f.index < out)]
        if len(bars) < 20:
            continue
        events.append((t, day, c_fri, bars, w1))


def run(th, ret, stop):
    rows = []
    for t, day, c_fri, bars, w1 in events:
        ends = bars.index + pd.Timedelta(hours=1)
        cand = [k for k in range(len(bars)) if ends[k] <= w1 and abs(bars.Close.iloc[k] / c_fri - 1) >= th]
        if not cand:
            continue
        k = cand[0]
        e = float(bars.Close.iloc[k])
        side = -1 if e > c_fri else 1  # fade
        move = e - c_fri
        tp = e - ret * move if ret else None
        sl = e + stop * move if stop else None
        px, why = float(bars.Close.iloc[-1]), "time"
        for m in range(k + 1, len(bars)):
            hi, lo = bars.High.iloc[m], bars.Low.iloc[m]
            if sl is not None and ((side < 0 and hi >= sl) or (side > 0 and lo <= sl)):
                px, why = sl, "stop"
                break
            if tp is not None and ((side < 0 and lo <= tp) or (side > 0 and hi >= tp)):
                px, why = tp, "tp"
                break
        rows.append({"t": t, "day": day, "w": e / c_fri - 1, "ret": side * (px / e - 1) - COST, "why": why})
    return pd.DataFrame(rows)


def summ(R):
    if R.empty:
        return {}
    m = R.groupby("day").ret.mean()
    half = R.day.sort_values().iloc[len(R) // 2]
    return {"n": len(R), "wk": R.day.nunique(), "avg": R.ret.mean(), "win": (R.ret > 0).mean(),
            "t": R.ret.mean() / (R.ret.std(ddof=1) / np.sqrt(len(R))), "t_wk": m.mean() / (m.std(ddof=1) / np.sqrt(len(m))),
            "wk_win": (m > 0).mean(), "h1": R[R.day < half].ret.mean(), "h2": R[R.day >= half].ret.mean(),
            "stops": (R.why == "stop").mean(), "tps": (R.why == "tp").mean()}


rows = []
for th, ret, stop in itertools.product((0.015, 0.02, 0.025, 0.03), (None, 0.5, 1.0), (None, 1.0, 2.0)):
    rows.append({"th": th, "tp_ret": ret, "stop_x": stop, **summ(run(th, ret, stop))})
pd.set_option("display.width", 220)
print(pd.DataFrame(rows).round(4).to_string(index=False))
R = run(0.02, None, None)
R.to_pickle(D / "r3c.pkl")
print("\nmonthly (th 2%, no tp/stop):")
print(R.groupby(pd.to_datetime(R.day).dt.to_period("M")).ret.agg(["size", "mean"]).round(4).T.to_string())
