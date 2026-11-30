"""R18: grading crypto dips (RSI(2) < 5 above the 200-day, BTC above its own; out above the 5-day or 10 days).
Candidates: dip-day volume vs its 20-day average (capitulation), depth of the 3-day drop in ATR, distance above the
200-day, and BTC's own RSI(2) (a market-wide flush vs a coin-specific one). 58 coins, 2017-2026, halves."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402
D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close; up = btc > btc.rolling(200).mean(); btc_r2 = rsi(btc, 2)
rows = []
for k, f in cr.items():
    c, a = f.Close, atr(f)
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(f.index).ffill().fillna(False)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    drop3 = (c - c.shift(3)) / a.shift(3)
    above = c / c.rolling(200).mean() - 1
    for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), a.to_numpy(), max_hold=10, fee=0.0007, fund=0.10 / 365):
        i = t["i"]; d = f.index[i]
        rows.append({"ret": t["ret"], "t": d, "vr": vr.iloc[i], "drop3": drop3.iloc[i], "above": above.iloc[i], "btc_r2": float(btc_r2.reindex(f.index).ffill().iloc[i])})
T = pd.DataFrame(rows).dropna()
pd.set_option("display.width", 200)
mid = pd.Timestamp("2022-01-01")
for col, labels in (("vr", ["量縮", "量中", "量大"]), ("drop3", ["跌最深", "跌中", "跌最淺"]), ("above", ["貼近200日線", "中", "遠高於200日線"]), ("btc_r2", ["BTC 也超跌", "中", "BTC 沒跌"])):
    q = pd.qcut(T[col], 3, labels=labels)
    g = T.groupby(q, observed=True).agg(n=("ret", "size"), lo=(col, "min"), hi=(col, "max"), avg=("ret", "mean"), med=("ret", "median"), win=("ret", lambda x: (x > 0).mean()))
    h = T.groupby([q, T.t >= mid], observed=True).ret.mean().unstack().rename(columns={False: "2017-21", True: "2022-26"})
    print(f"\n{col}:"); print(pd.concat([g, h], axis=1).round(4).to_string())

# combined score with round thresholds: quiet volume, well above the 200-day, BTC also oversold
T["score"] = (T.vr < 0.8).astype(int) + (T.above > 0.3).astype(int) + (T.btc_r2 < 10).astype(int)
g = T.groupby("score").agg(n=("ret", "size"), avg=("ret", "mean"), med=("ret", "median"), win=("ret", lambda x: (x > 0).mean()))
h = T.groupby(["score", T.t >= mid]).ret.mean().unstack().rename(columns={False: "2017-21", True: "2022-26"})
print("\ncombined score (0-3):"); print(pd.concat([g, h], axis=1).round(4).to_string())
