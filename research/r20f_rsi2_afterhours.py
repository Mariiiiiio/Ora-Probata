"""R20f: the US RSI(2) plan fires at 16:10 New York and the perp is bought after hours. On graded signal days in the
Pionex era: the perp's price 1-3 hours after the close vs the official close (what the research bought), and the trade
from each. Usage: python research/r20f_rsi2_afterhours.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
NY = "America/New_York"
H = {**pd.read_pickle(D / "pionex_60M.pkl"), **pd.read_pickle(D / "pionex_60M_more.pkl")}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us_pionex_long.pkl"), **pd.read_pickle(D / "us.pkl")}
spy = Y["SPY"].Close
spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
rows = []
for t, f in Y.items():
    s = f"{t}X_USDT_PERP"
    if t == "SPY" or s not in H or len(f) < 260:
        continue
    h = H[s].copy(); h.index = h.index.tz_convert(NY)
    c, a = f.Close, atr(f)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
    score = ((spy_r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
             + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
    news = (c - c.shift(1)) / a.shift(1) < -2.5
    hi, cl = f.High.to_numpy(float), c.to_numpy(float)
    for i in np.flatnonzero((first(cond) & (score >= 2) & ~news).to_numpy()):
        d = f.index[i]
        if d < h.index[0].tz_localize(None) or i >= len(cl) - 11:
            continue
        j = next((k for k in range(i + 1, i + 21) if cl[k] > hi[k - 1]), i + 20)
        row = {"t": t, "day": d, "close": cl[i], "exit": cl[j]}
        for hh in (17, 18, 19):
            at = pd.Timestamp(d).tz_localize(NY) + pd.Timedelta(hours=hh)
            bar = h[h.index + pd.Timedelta(hours=1) <= at]
            row[f"p{hh}"] = float(bar.Close.iloc[-1]) / cl[i] - 1 if len(bar) and bar.index[-1] >= at - pd.Timedelta(hours=2) else np.nan
        rows.append(row)
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print("graded signals in the Pionex era:", len(T), "names", T.t.nunique())
print("perp after hours vs the official close (mean / median):")
print(T[["p17", "p18", "p19"]].agg(["mean", "median", "count"]).round(4).to_string())
T["ret_close"] = T.exit / T.close - 1
for hh in (17, 18, 19):
    T[f"ret_{hh}"] = T.exit / (T.close * (1 + T[f"p{hh}"])) - 1
print("trade (gross) from the close vs from the perp after hours:", T[["ret_close", "ret_17", "ret_18", "ret_19"]].mean().round(4).to_dict())
