"""R4d: crypto trend longs (vote turns +1 with BTC above its 200-day, grade A/B as live): does the margin of the signal
close over the highest of the three averages (in ATR) separate whipsaws from runs? 58 coins 2017-2026, halves.
Usage: python research/r4d_trend_margin.py"""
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
up = btc > btc.rolling(200).mean()
rows = []
for k, f in cr.items():
    c, a = f.Close, atr(f)
    v = vote(c)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    top = pd.concat([c.rolling(n).mean() for n in (20, 50, 100)], axis=1).max(axis=1)
    reg = up.reindex(f.index).ffill().fillna(False)
    grade = (vr >= 1.0).astype(int) + (dd90 > -0.2).astype(int)
    ent = (v == 1) & (v.shift(1) != 1) & reg & (grade >= 1)
    for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), a.to_numpy(), sl=1.5, fee=0.0007, fund=0.10 / 365):
        i = t["i"]
        rows.append({"t": f.index[i], "ret": t["ret"], "grade": "A" if grade.iloc[i] == 2 else "B", "margin": (c.iloc[i] - top.iloc[i]) / a.iloc[i],
                     "day_ret": (c.iloc[i] / c.iloc[i - 1] - 1) / (a.iloc[i] / c.iloc[i]), "hold": t["hold"], "why": t["why"]})
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
print("trades", len(T))
for col, bins in (("margin", [-9, 0.1, 0.25, 0.5, 1.0, 99]), ("day_ret", [-99, 0.5, 1.0, 1.5, 2.5, 99])):
    q = pd.cut(T[col], bins)
    g = T.groupby([q, "half"], observed=True).ret.agg(["size", "mean"]).unstack()
    g["whipsaw_1d"] = T.groupby(q, observed=True).apply(lambda x: ((x.hold <= 2) & (x.ret < 0)).mean())
    print(f"\n{col} (ATR):\n{g.round(4).to_string()}")
    for gr in ("A", "B"):
        x = T[T.grade == gr]
        print(f"  grade {gr}:", x.groupby(pd.cut(x[col], bins), observed=True).ret.agg(["size", "mean"]).round(4).to_dict("index"))
