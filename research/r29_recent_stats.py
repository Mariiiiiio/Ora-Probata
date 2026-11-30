"""R29: each live grade's record since 2022 next to the full research period, for the tickets (the long-run average
overstates signals that have faded). Trend A/B longs (BTC regime, btcweak), crypto dips by grade (5-day exit, 10 days),
US RSI(2) A (prior-high exit), earnings gaps. Usage: python research/r29_recent_stats.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up, bv, br2 = btc > btc.rolling(200).mean(), vote(btc), rsi(btc, 2)
rows = []
for k, f in cr.items():
    c, a = f.Close, atr(f)
    v = vote(c)
    reg = up.reindex(f.index).ffill().fillna(False)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    gn = (vr >= 1).astype(int) + (dd90 > -0.2).astype(int)
    weak_btc = (bv.reindex(f.index).ffill() < 0) & (k != "BTC")
    ent = (v == 1) & (v.shift(1) != 1) & reg & (gn >= 1) & ~((gn == 1) & weak_btc)
    for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), a.to_numpy(), sl=1.5, fee=0.0007, fund=0.10 / 365):
        rows.append({"key": "trendA" if gn.iloc[t["i"]] == 2 else "trendB", "t": t["t"], "ret": t["ret"]})
    sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & reg
    for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), a.to_numpy(), max_hold=10, fee=0.0007, fund=0.10 / 365):
        s_ = int(sc.iloc[t["i"]])
        if s_ >= 1:
            rows.append({"key": "cdipA" if s_ >= 2 else "cdipB", "t": t["t"], "ret": t["ret"]})
with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402
spy = G.new["SPY"].Close
spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
for t_, f in G.new.items():
    if t_ == "SPY":
        continue
    c, a = f.Close, atr(f)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
    score = ((spy_r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
             + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
    news = (c - c.shift(1)) / a.shift(1) < -2.5
    ex = pd.Series(np.r_[False, c.to_numpy()[1:] > f.High.to_numpy()[:-1]], c.index)
    for t in simulate(f, (first(cond) & (score >= 2) & ~news).to_numpy(), 1, ex.to_numpy(), a.to_numpy(), fee=FEE, fund=FUND, max_hold=20):
        rows.append({"key": "rsi2", "t": t["t"], "ret": t["ret"]})
T = pd.DataFrame(rows)
P = pd.read_pickle(D / "r21.pkl")  # earnings gaps (r21: the plan's rule, entry at the open)
T = pd.concat([T, pd.DataFrame({"key": "pead", "t": P.day, "ret": P.ret})])
T["recent"] = T.t >= "2022-01-01"
out = T.groupby(["key", "recent"]).ret.agg(n="size", win=lambda x: (x > 0).mean(), avg="mean").unstack()
pd.set_option("display.width", 200)
print(out.round(4).to_string())
