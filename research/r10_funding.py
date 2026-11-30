"""R10: does crowding (funding paid by longs) at entry predict worse crypto trend / dip trades? Binance funding as the
proxy (Pionex history is short). Own funding = average of the 9 prints before the signal close (3 days); market funding
= the median of that across coins. Trades from the live rules (trend A/B longs with BTC above its 200-day; dips).
Usage: python research/r10_funding.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
CR = pd.read_pickle(D / "crypto.pkl")
FR = pd.read_pickle(D / "funding.pkl")
btc = CR["BTC"].Close
up = btc > btc.rolling(200).mean()
# daily: average funding of the 3 days ending at each UTC close (prints at 00/08/16 UTC: the close's own print included)
daily = {c: s.resample("1D", label="right", closed="right").mean().rolling(3).mean() for c, s in FR.items()}
mkt = pd.DataFrame(daily).median(axis=1)
rows = []
for c, f in CR.items():
    if c not in daily:
        continue
    f = f[f.index >= "2020-01-01"]
    if len(f) < 300:
        continue
    cl, an = f.Close, atr(f).to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False)
    v = vote(cl)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = cl / cl.rolling(90).max() - 1
    grade = (vr >= 1.0).astype(int) + (dd90 > -0.2).astype(int)
    ent = (v == 1) & (v.shift(1) != 1) & reg & (grade >= 1)
    fam = [("trend", simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365))]
    cond = (cl > cl.rolling(200).mean()) & (rsi(cl, 2) < 5) & reg
    fam.append(("dip", simulate(f, first(cond).to_numpy(), 1, (cl > cl.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365)))
    own = daily[c]
    own.index = own.index.tz_localize(None).normalize() - pd.Timedelta(days=1)  # label by the bar the close belongs to
    m = mkt.copy()
    m.index = m.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
    for name, ts in fam:
        for t in ts:
            d = pd.Timestamp(f.index[t["i"]]).normalize()
            rows.append({"fam": name, "coin": c, "t": d, "ret": t["ret"], "own": own.get(d, np.nan), "mkt": m.get(d, np.nan),
                         "grade": "A" if grade.iloc[t["i"]] == 2 else "B"})
T = pd.DataFrame(rows).dropna(subset=["own", "mkt"])
T["own_ann"], T["mkt_ann"] = T.own * 3 * 365, T.mkt * 3 * 365
pd.set_option("display.width", 200)
for fam, g in T.groupby("fam"):
    print(f"\n{fam}: n={len(g)}, 2020-2026")
    for k in ("own_ann", "mkt_ann"):
        q = pd.qcut(g[k], 4, labels=["低", "中低", "中高", "高"], duplicates="drop")
        print(f"  by {k} quartile:", g.groupby(q, observed=True).agg(n=("ret", "size"), lo=(k, "min"), hi=(k, "max"), avg=("ret", "mean"),
                                                                       med=("ret", "median"), win=("ret", lambda x: (x > 0).mean())).round(4).to_dict("index"))
    for th in (0.10, 0.20, 0.30, 0.50):
        hi_ = g[g.own_ann > th]
        print(f"  own funding > {th:.0%}/yr: n={len(hi_)} avg={hi_.ret.mean():+.4f} | rest n={len(g) - len(hi_)} avg={g[g.own_ann <= th].ret.mean():+.4f}")
    g = g.assign(half=np.where(g.t < "2023-01-01", "2020-22", "2023-26"))
    for h, gh in g.groupby("half"):
        hi_ = gh[gh.own_ann > 0.20]
        print(f"  {h}: own>20% n={len(hi_)} avg={hi_.ret.mean():+.4f} vs rest {gh[gh.own_ann <= 0.20].ret.mean():+.4f}")
