"""R23: are the crypto grades a property of a few coins? Trend A/B (volume >= 20-day average, within 20% of the 90-day
high) and the dip score (quiet volume, > 30% above the 200-day, BTC RSI(2) < 10) on two disjoint coin groups (every
other coin alphabetically), each split by time. Usage: python research/r23_coin_split.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up, btc_r2 = btc > btc.rolling(200).mean(), rsi(btc, 2)
names = sorted(cr)
grp = {k: "G1" if i % 2 == 0 else "G2" for i, k in enumerate(names)}
rows = []
for k, f in cr.items():
    c, a = f.Close, atr(f)
    an = a.to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False)
    v = vote(c)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    for t in simulate(f, ((v == 1) & (v.shift(1) != 1) & reg).to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365):
        i = t["i"]
        n = int(vr.iloc[i] >= 1.0) + int(dd90.iloc[i] > -0.2)
        rows.append({"fam": "trend", "coin": k, "t": f.index[i], "ret": t["ret"], "grade": {2: "A", 1: "B", 0: "none"}[n]})
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & reg
    above = c / c.rolling(200).mean() - 1
    br2 = btc_r2.reindex(f.index).ffill()
    for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365):
        i = t["i"]
        sc = int(vr.iloc[i] < 0.8) + int(above.iloc[i] > 0.3) + int(br2.iloc[i] < 10)
        rows.append({"fam": "dip", "coin": k, "t": f.index[i], "ret": t["ret"], "grade": {0: "0", 1: "1"}.get(sc, "2-3")})
T = pd.DataFrame(rows)
T["grp"] = T.coin.map(grp)
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
for fam, g in T.groupby("fam"):
    out = g.groupby(["grade", "grp", "half"]).ret.agg(["size", "mean"]).unstack(["grp", "half"])
    print(f"\n{fam}: avg per trade (n) by coin group and period")
    print(out["mean"].round(4).to_string())
    print(out["size"].to_string())

# trend B after the live btcweak filter (alts skip B while BTC's own vote is below 0)
bv = vote(btc)
B_ = T[(T.fam == "trend") & (T.grade == "B")].copy()
B_["btc_vote"] = [float(bv.get(t, np.nan)) for t in B_.t]
B_["kept"] = (B_.coin == "BTC") | (B_.btc_vote >= 0)
print("\ntrend B with the btcweak filter: avg (n)")
print(B_.groupby(["kept", "grp", "half"]).ret.agg(["mean", "size"]).unstack(["grp", "half"]).round(4).to_string())
