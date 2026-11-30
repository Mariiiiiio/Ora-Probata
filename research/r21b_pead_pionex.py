"""R21b: the earnings-gap rule (r11c: gap >= 10%, or >= 7% above the 60-day; buy the reaction day's open, 15 sessions,
2.5 ATR stop) on the Pionex stock perps outside the 100-name design set (small caps, recent listings). Report dates
from Yahoo (cached to data/earnings_pionex.pkl). Usage: python research/r21b_pead_pionex.py"""
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

D = Path(__file__).parent / "data"
L = pd.read_pickle(D / "us_pionex_long.pkl")
ETF = {"BNO", "CPER", "GSG", "UNG", "URA", "EWJ", "EWY", "EWZ", "VGK", "SOXX", "DRAM"}
cache = D / "earnings_pionex.pkl"
if cache.exists():
    E = pd.read_pickle(cache)
else:
    E = {}
    for t in sorted(set(L) - ETF):
        try:
            e = yf.Ticker(t).get_earnings_dates(limit=60)
        except Exception as ex:
            print(t, "error", str(ex)[:60], flush=True)
            continue
        if e is not None and not e.empty:
            E[t] = e[e.index <= pd.Timestamp.now(tz=e.index.tz)]
        time.sleep(0.6)
    pd.to_pickle(E, cache)
print("names with report dates:", len(E))
COST, FUND = 0.0016, 0.05 / 252


def atr(f, n=14):
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


rows = []
for t, e in E.items():
    f = L.get(t)
    if f is None:
        continue
    idx, a = f.index, atr(f)
    lo, cl, op = f.Low.to_numpy(), f.Close.to_numpy(), f.Open.to_numpy()
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 16 >= len(idx):
            continue
        o, gap = op[k], op[k] / cl[k - 1] - 1
        if not ((gap >= 0.07 and cl[k - 1] > cl[k - 60:k].mean()) or gap >= 0.10):
            continue
        sl, px = o - 2.5 * float(a.iloc[k - 1]), cl[k + 14]
        for j in range(k, k + 15):
            if j > k and op[j] <= sl:
                px = op[j]; break
            if lo[j] <= sl:
                px = sl; break
        rows.append({"t": t, "day": fd, "gap": gap, "ret": px / o - 1 - COST - FUND * 15})
T = pd.DataFrame(rows)
if len(T):
    t_ = T.ret.mean() / (T.ret.std(ddof=1) / np.sqrt(len(T)))
    print(f"gap-ups: n={len(T)} names={T.t.nunique()} {T.day.min().date()}..{T.day.max().date()} avg={T.ret.mean():+.4f} "
          f"med={T.ret.median():+.4f} win={(T.ret > 0).mean():.3f} t={t_:.2f}")
    print("by year:", T.groupby(T.day.dt.year).ret.agg(["size", "mean"]).round(4).T.to_dict())
    print("by gap:", T.groupby(pd.cut(T.gap, [0.07, 0.1, 0.15, 0.25, 9])).ret.agg(["size", "mean"]).round(4).to_dict("index"))
