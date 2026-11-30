"""R27: should the dip plans' disaster line be a real stop order on Pionex? Crypto dips (score >= 1, out at the first
close above the 5-day average or 10 days) and US RSI(2) dips (2-3 points, no news, out at the first close above the
prior day's high, 20 days max). Variants: no stop (research), a resting stop k ATR under the entry (filled at the stop,
or at the open when it gaps through), or a close-based exit when a close ends k ATR under the entry.
Usage: python research/r27_disaster_stop.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402

D = Path(__file__).parent / "data"
VARIANTS = [("none", None, None), ("stop 2.5", "stop", 2.5), ("stop 3", "stop", 3.0), ("stop 4", "stop", 4.0), ("stop 5", "stop", 5.0),
            ("close 3", "close", 3.0), ("close 4", "close", 4.0)]


def trades(f, ent, exit_sig, fee, fund, max_hold, label):
    o, l, c = (f[k].to_numpy(float) for k in ("Open", "Low", "Close"))
    a = atr(f).to_numpy()
    n, out, nxt = len(c), [], 0
    for i in np.flatnonzero(ent):
        if i < nxt or i >= n - max_hold - 1 or not np.isfinite(a[i]):
            continue
        row = {"set": label, "t": f.index[i]}
        base_j = None
        for name, kind, k in VARIANTS:
            px, j = None, None
            lvl = c[i] - k * a[i] if k else None
            for m in range(i + 1, i + max_hold + 1):
                if kind == "stop" and o[m] <= lvl:
                    px, j = o[m], m; break
                if kind == "stop" and l[m] <= lvl:
                    px, j = lvl, m; break
                if exit_sig[m]:
                    px, j = c[m], m; break
                if kind == "close" and c[m] <= lvl:
                    px, j = c[m], m; break
            if j is None:
                j = i + max_hold; px = c[j]
            row[name] = px / c[i] - 1 - 2 * fee - fund * (j - i)
            if name == "none":
                base_j = j
        nxt = base_j + 1
        out.append(row)
    return out


rows = []
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up, br2 = btc > btc.rolling(200).mean(), rsi(btc, 2)
for k, f in cr.items():
    c = f.Close
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(f.index).ffill().fillna(False)
    rows += trades(f, (first(cond) & (sc >= 1)).to_numpy(), (c > c.rolling(5).mean()).to_numpy(), 0.0007, 0.10 / 365, 10, "crypto dip")


def us_rows(data, start, label):
    spy = data["SPY"].Close
    spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    out = []
    for t, f in data.items():
        if t == "SPY" or len(f) < 260:
            continue
        f = f[f.index >= pd.Timestamp(start) - pd.Timedelta(days=400)]
        c, a = f.Close, atr(f)
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
        score = ((spy_r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
                 + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
        news = (c - c.shift(1)) / a.shift(1) < -2.5
        ent = first(cond) & (score >= 2) & ~news & (c.index >= pd.Timestamp(start))
        ex = np.r_[False, c.to_numpy()[1:] > f.High.to_numpy()[:-1]]
        out += trades(f, ent.to_numpy(), ex, FEE, FUND, 20, label)
    return out


rows += us_rows(G.new, "2005-01-01", "US dip (design)")
rows += us_rows(pd.read_pickle(D / "us_old.pkl"), "1995-01-01", "US dip (OOS 1995-04)")
rows += us_rows({**pd.read_pickle(D / "us_pionex_long.pkl"), "SPY": pd.read_pickle(D / "us.pkl")["SPY"]}, "2011-01-01", "US dip (Pionex-only)")
T = pd.DataFrame(rows)
names = [v[0] for v in VARIANTS]
pd.set_option("display.width", 220)
for label, g in T.groupby("set", sort=False):
    print(f"\n{label}: n={len(g)}")
    print(pd.DataFrame({nm: {"avg": g[nm].mean(), "win": (g[nm] > 0).mean(), "worst": g[nm].min(), "p1": g[nm].quantile(0.01),
                             "sd": g[nm].std(ddof=1), "avg/sd": g[nm].mean() / g[nm].std(ddof=1)} for nm in names}).round(4).to_string())
    half = g.t.sort_values().iloc[len(g) // 2]
    print("  by half (avg):", {nm: (round(g[g.t < half][nm].mean(), 4), round(g[g.t >= half][nm].mean(), 4)) for nm in ("none", "stop 3", "stop 4", "close 3")})
