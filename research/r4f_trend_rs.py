"""R4f: crypto trend longs (live rules: vote turns +1, BTC above its 200-day, grade A/B): does strength against BTC at the
signal (30-day return minus BTC's; also 90-day) or BTC's own vote separate the trades? 58 coins 2017-2026, by half and
grade, plus disjoint coin halves. Usage: python research/r4f_trend_rs.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up, bv = btc > btc.rolling(200).mean(), vote(btc)
names = sorted(cr)
rows = []
for k, f in cr.items():
    if k == "BTC":
        continue
    c, a = f.Close, atr(f)
    v = vote(c)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    grade = (vr >= 1.0).astype(int) + (dd90 > -0.2).astype(int)
    reg = up.reindex(f.index).ffill().fillna(False)
    rs30 = c.pct_change(30) - btc.pct_change(30).reindex(f.index)
    rs90 = c.pct_change(90) - btc.pct_change(90).reindex(f.index)
    ent = (v == 1) & (v.shift(1) != 1) & reg & (grade >= 1)
    for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), a.to_numpy(), sl=1.5, fee=0.0007, fund=0.10 / 365):
        i = t["i"]
        rows.append({"coin": k, "t": f.index[i], "ret": t["ret"], "grade": "A" if grade.iloc[i] == 2 else "B", "rs30": rs30.iloc[i], "rs90": rs90.iloc[i],
                     "btc_vote": float(bv.reindex(f.index).ffill().iloc[i]), "grp": "G1" if names.index(k) % 2 == 0 else "G2"})
T = pd.DataFrame(rows).dropna()
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
print("alt trend longs:", len(T))
for col in ("rs30", "rs90"):
    q = pd.qcut(T[col], 3, labels=["弱於 BTC", "中", "強於 BTC"])
    print(f"\n{col}:")
    print(T.groupby([q, "half"], observed=True).ret.agg(["size", "mean"]).unstack().round(4).to_string())
    print(T.groupby([q, "grade"], observed=True).ret.mean().unstack().round(4).to_string())
    print(T.groupby([q, "grp"], observed=True).ret.mean().unstack().round(4).to_string())
    print("  bounds:", T.groupby(q, observed=True)[col].agg(["min", "max"]).round(3).to_dict("index"))
print("\nBTC vote at the signal:")
print(T.groupby([T.btc_vote.round(2), "half"]).ret.agg(["size", "mean"]).unstack().round(4).to_string())
T["weak"] = T.rs30 < 0
print("\nweaker than BTC over 30 days (rs30 < 0) vs not:")
print(T.groupby(["weak", "half"]).ret.agg(["size", "mean"]).unstack().round(4).to_string())
print("all:", T.groupby("weak").ret.agg(["size", "mean", "median"]).round(4).to_dict("index"))
