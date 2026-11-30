"""R16: two refinements. (b) earnings gaps: does reaction-day volume (vs its 50-day average) strengthen the drift?
(d) crypto trend A/B: does requiring BTC's own vote to be fully long (or not) change the trade?"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from sim import atr, simulate  # noqa: E402
D = Path(__file__).parent / "data"

# (b)
E = pd.read_pickle(D / "earnings.pkl"); Y = pd.read_pickle(D / "us.pkl")
rows = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]; idx = f.index; a = atr(f)
    for ts in e.index:
        local = ts.tz_convert("America/New_York"); day = pd.Timestamp(local.date()); later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 16 >= len(idx):
            continue
        o = float(f.Open.iloc[k]); gap = o / f.Close.iloc[k - 1] - 1
        upt = f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()
        if not ((gap >= 0.07 and upt) or gap >= 0.10):
            continue
        vr = f.Volume.iloc[k] / f.Volume.iloc[k - 50:k].mean()
        sl = o - 2.5 * float(a.iloc[k - 1]); px = float(f.Close.iloc[k + 14])
        for j in range(k, k + 15):
            if j > k and f.Open.iloc[j] <= sl: px = float(f.Open.iloc[j]); break
            if f.Low.iloc[j] <= sl: px = sl; break
        rows.append({"vr": vr, "ret": px / o - 1 - 0.0016, "gap": gap, "day": fd})
T = pd.DataFrame(rows)
T["vq"] = pd.qcut(T.vr, 3, labels=["量低", "量中", "量高"])
print("(b) earnings gaps by reaction-day volume (x its 50-day average):")
print(T.groupby("vq", observed=True).agg(n=("ret", "size"), vr_lo=("vr", "min"), vr_hi=("vr", "max"), avg=("ret", "mean"), med=("ret", "median"),
      win=("ret", lambda x: (x > 0).mean())).round(4).to_string())
mid = T.day.sort_values().iloc[len(T) // 2]
for nm, g in (("first half", T[T.day < mid]), ("second half", T[T.day >= mid])):
    print(" ", nm, g.groupby("vq", observed=True).ret.mean().round(4).to_dict())

# (d)
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close; up = btc > btc.rolling(200).mean(); bv = vote(btc)
rows = []
for k, f in cr.items():
    if k == "BTC":
        continue
    c, an = f.Close, atr(f).to_numpy(); v = vote(c)
    reg = up.reindex(f.index).ffill().fillna(False)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1); dd90 = c / c.rolling(90).max() - 1
    g = (vr >= 1).astype(int) + (dd90 > -0.2).astype(int)
    ent = (v == 1) & (v.shift(1) != 1) & reg & (g >= 1)
    for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365):
        d = f.index[t["i"]]
        rows.append({"ret": t["ret"], "btc_vote": round(float(bv.reindex(f.index).ffill().loc[d]), 2), "grade": "A" if g.iloc[t["i"]] == 2 else "B", "t": d})
T = pd.DataFrame(rows)
print("\n(d) alt trend trades by BTC's own vote at entry:")
print(T.groupby(["grade", "btc_vote"]).agg(n=("ret", "size"), avg=("ret", "mean"), med=("ret", "median"), win=("ret", lambda x: (x > 0).mean())).round(4).to_string())
for nm, g in (("2017-21", T[T.t < "2022-01-01"]), ("2022-26", T[T.t >= "2022-01-01"])):
    print(" ", nm, g.groupby(g.btc_vote == 1.0).ret.mean().round(4).rename({True: "BTC 全多", False: "BTC 非全多"}).to_dict())
