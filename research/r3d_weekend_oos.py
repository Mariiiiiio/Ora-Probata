"""R3d: out of sample for the weekend fade. The live rule (designed on 21 perps): the first hourly close 2.5% or more
away from Friday's official close between Saturday 12:00 and Sunday 17:00 New York, faded; target halfway back to
Friday's close; stop when the move triples; out Monday 09:00. Applied unchanged to the 88 other Pionex stock perps."""
import sys
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "pionex_60M_more.pkl")
cache = D / "us_more_daily.pkl"
tick = [s[:-11] for s in H]
if cache.exists():
    Y = pd.read_pickle(cache)
else:
    df = yf.download(tick, start="2025-06-01", auto_adjust=False, progress=False, group_by="ticker", threads=True)
    Y = {}
    for t in tick:
        try:
            f = df[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(f) > 20:
            Y[t] = f
    pd.to_pickle(Y, cache)
NY, COST = "America/New_York", 0.0016
rows = []
for s, f in H.items():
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
        rows.append({"t": t, "day": day, "w": e / c_fri - 1, "ret": side * (px / e - 1) - COST, "why": why})
R = pd.DataFrame(rows)
m = R.groupby("day").ret.mean()
print(f"88 new perps: n={len(R)} stocks={R.t.nunique()} weekends={R.day.nunique()} avg={R.ret.mean():+.4f} med={R.ret.median():+.4f} "
      f"win={(R.ret > 0).mean():.2f} t={R.ret.mean() / (R.ret.std(ddof=1) / np.sqrt(len(R))):+.2f} t_weekend={m.mean() / (m.std(ddof=1) / np.sqrt(len(m))):+.2f} "
      f"weekend_win={(m > 0).mean():.2f} exits={R.why.value_counts(normalize=True).round(2).to_dict()}")
print("up-moves faded:", round(R[R.w > 0].ret.mean(), 4), (R.w > 0).sum(), "| down-moves faded:", round(R[R.w < 0].ret.mean(), 4), (R.w < 0).sum())
print("worst:", R.sort_values("ret").head(5)[["t", "day", "w", "ret"]].round(3).values.tolist())
print("by month:", R.groupby(pd.to_datetime(R.day).dt.to_period("M")).ret.agg(["size", "mean"]).round(4).T.to_string())
R.to_pickle(D / "r3d.pkl")
