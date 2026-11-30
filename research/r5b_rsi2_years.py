"""R5b: the refined US RSI(2) dip (RSI(2) < 5 above the 200-day, SPY above its 200-day, out above the 5-day) year by year."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402
D = Path(__file__).parent / "data"
us = {k: f[f.index >= "2005-01-01"] for k, f in pd.read_pickle(D / "us.pkl").items() if len(f[f.index >= "2005-01-01"]) >= 400}
spy = us["SPY"].Close; spy_up = spy > spy.rolling(200).mean()
rows = []
for t, f in us.items():
    c = f.Close
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
    for x in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), atr(f).to_numpy(), fee=0.0008, fund=0.05 / 365):
        s0, s1 = spy.asof(f.index[x["i"]]), spy.asof(f.index[x["j"]])
        rows.append({"y": x["t"].year, "ret": x["ret"], "vs_spy": x["ret"] - (s1 / s0 - 1)})
T = pd.DataFrame(rows)
g = T.groupby("y").agg(n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()), vs_spy=("vs_spy", "mean"))
print(g.round(4).T.to_string())
print("2020+:", T[T.y >= 2020].ret.mean().round(4), "n", (T.y >= 2020).sum(), "| 2005-19:", T[T.y < 2020].ret.mean().round(4))
