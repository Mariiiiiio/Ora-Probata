"""R24: can the dip trades leave on a resting limit instead of watching the close? The rule: out at the first close above
the 5-day average, i.e. above the mean of the 4 closes before it. A sell limit at that level, renewed each day, fills
intraday (at the open if it gaps above). US RSI(2) dips graded 2-3 points (r20b), crypto dips (A/B scores), entry at the
signal close; crypto keeps its 10-day limit. Usage: python research/r24_limit_exit.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"


def trades(f, ent, fee, fund, max_hold=None):
    o, h, c = (f[k].to_numpy(float) for k in ("Open", "High", "Close"))
    n, out, nxt = len(c), [], 0
    for i in np.flatnonzero(ent):
        if i < nxt or i < 5 or i >= n - 1:
            continue
        res = {}
        for mode in ("close", "limit"):
            j, px = None, None
            for k in range(i + 1, n):
                lvl = c[k - 4:k].mean()  # the close above which the 5-day average is beaten
                if mode == "limit" and o[k] >= lvl:
                    j, px = k, o[k]; break
                if mode == "limit" and h[k] >= lvl:
                    j, px = k, lvl; break
                if mode == "close" and c[k] > lvl:
                    j, px = k, c[k]; break
                if max_hold and k - i >= max_hold:
                    j, px = k, c[k]; break
            if j is None:
                j, px = n - 1, c[-1]
            res[mode] = (px / c[i] - 1 - 2 * fee - fund * (j - i), j - i)
        nxt = max(i + res["close"][1], i + res["limit"][1]) + 1
        out.append({"t": f.index[i], "close": res["close"][0], "limit": res["limit"][0], "h_close": res["close"][1], "h_limit": res["limit"][1]})
    return out


rows = []
with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # US signals with their score
for x in G.signals(G.new, "2005-01-01"):
    pass
us = {k: f for k, f in G.new.items()}
spy = us["SPY"].Close
spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
for t, f in us.items():
    c, a = f.Close, atr(f)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
    above, r5a = c / c.rolling(200).mean() - 1, (c / c.shift(5) - 1) / (a / c)
    drop = (c - c.shift(1)) / a.shift(1)
    score = (spy_r2.reindex(c.index).ffill() < 30).astype(int) + (above > 0.06).astype(int) + (r5a <= -2.5).astype(int)
    ent = first(cond) & (score >= 2) & (drop >= -2.5)
    for r in trades(f, ent.to_numpy(), FEE, FUND):
        rows.append({"fam": "US RSI2 A", **r})
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
bup, br2 = btc > btc.rolling(200).mean(), rsi(btc, 2)
for k, f in cr.items():
    c = f.Close
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & bup.reindex(f.index).ffill().fillna(False)
    for r in trades(f, (first(cond) & (sc >= 1)).to_numpy(), 0.0007, 0.10 / 365, max_hold=10):
        rows.append({"fam": "crypto dip A/B", **r})
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2016-01-01", "-2015", np.where(T.t < "2022-01-01", "2016-21", "2022-"))
pd.set_option("display.width", 200)
for fam, g in T.groupby("fam"):
    print(f"\n{fam}: n={len(g)}")
    print(pd.DataFrame({m: {"avg": g[m].mean(), "med": g[m].median(), "win": (g[m] > 0).mean(), "hold": g[f"h_{m}"].mean(),
                            "per_day": g[m].sum() / g[f"h_{m}"].sum()} for m in ("close", "limit")}).round(4).to_string())
    print(g.groupby("half")[["close", "limit"]].mean().round(4).to_string())
