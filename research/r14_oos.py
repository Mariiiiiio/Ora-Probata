"""R14: out of sample. The crypto trend plan (vote turns +1, BTC above its 200-day, exit on the first lost average, 1.5 ATR
stop) and its A/B grades were designed on 2017-2026. Here: 2014-09 .. 2016-12, coins that traded then, never seen.
Also the dip plan (RSI(2) < 5 above the 200-day, BTC above its own)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate, stats  # noqa: E402
D = Path(__file__).parent / "data"
cr = pd.read_pickle(D / "crypto.pkl")
btc = cr["BTC"].Close
up = btc > btc.rolling(200).mean()
rows = []
for k, f in cr.items():
    f = f[f.index < "2017-01-01"]
    if len(f) < 250:
        continue
    c, an = f.Close, atr(f).to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False)
    v = vote(c)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    ent = (v == 1) & (v.shift(1) != 1) & reg
    for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365):
        n = int(vr.iloc[t["i"]] >= 1.0) + int(dd90.iloc[t["i"]] > -0.2)
        rows.append({"coin": k, "fam": "A" if n == 2 else "B" if n == 1 else "none", "ret": t["ret"], "t": t["t"]})
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & reg
    for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365):
        rows.append({"coin": k, "fam": "dip", "ret": t["ret"], "t": t["t"]})
T = pd.DataFrame(rows)
print("coins:", sorted(T.coin.unique()), "period:", T.t.min().date(), "..", T.t.max().date())
for fam, g in T.groupby("fam"):
    r = g.ret
    print(f"{fam:5s} n={len(r):3d} avg={r.mean():+.4f} med={r.median():+.4f} win={(r > 0).mean():.2f} t={r.mean() / (r.std(ddof=1) / np.sqrt(len(r))) if len(r) > 2 else 0:+.2f}")
