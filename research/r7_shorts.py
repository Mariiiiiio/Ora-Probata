"""R7: a better crypto short? The mirror of the dip buy: in a downtrend (coin below its 200-day, BTC below its own),
short a bounce when RSI(2) goes above a threshold, cover at the first close below the 5-day. Compared with the
current trend short (vote turns -1, coin weaker than BTC). Usage: python research/r7_shorts.py"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE, FUND, NOW  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
btc_dn = btc < btc.rolling(200).mean()
rows = []
for th, ex, sl, filt in itertools.product((90, 95, 98), ("跌破5日線", "RSI2<30"), (None, 3.0), ("btc下", "不限")):
    trades, pnl = [], []
    for k, f in cr.items():
        c = f.Close
        cond = (c < c.rolling(200).mean()) & (rsi(c, 2) > th)
        if filt == "btc下":
            cond &= btc_dn.reindex(f.index).ffill().fillna(False)
        exit_ = (c < c.rolling(5).mean()) if ex == "跌破5日線" else (rsi(c, 2) < 30)
        ts = simulate(f, first(cond).to_numpy(), -1, exit_.fillna(False).to_numpy(), atr(f).to_numpy(), sl=sl, fee=FEE, fund=FUND)
        for t in ts:
            t["coin"] = k
        trades += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    s = stats(trades)
    T = pd.DataFrame(trades) if trades else pd.DataFrame({"ret": [], "coin": []})
    rows.append({"rsi>": th, "exit": ex, "stop": sl, "regime": filt, "n": s.get("n", 0), "win": s.get("win"), "avg": s.get("avg"), "pf": s.get("pf"),
                 "hold": s.get("hold"), "worst": s.get("worst"), **curve_stats(P), "sh1": curve_stats(P[P.index < "2022-01-01"])["sharpe"],
                 "sh2": curve_stats(P[P.index >= "2022-01-01"])["sharpe"], "now_avg": T[T.coin.isin(NOW)].ret.mean() if len(T) else None})
R = pd.DataFrame(rows)
pd.set_option("display.width", 230)
print(R.sort_values("sharpe", ascending=False).round(4).to_string(index=False))
