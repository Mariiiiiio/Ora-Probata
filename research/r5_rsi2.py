"""R5: refine the US RSI(2) dip-buy (close above its 200-day, RSI(2) under a threshold; no stop).
Variants: threshold, market regime (SPY above its 200-day), exits (close above the 5-day, RSI(2) above 70, first up
close), and a 10-day time stop. Usage: python research/r5_rsi2.py"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import FEE, FUND, PIONEX, first, rsi  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

data = pd.read_pickle(Path(__file__).parent / "data" / "us.pkl")
data = {k: f[f.index >= "2005-01-01"] for k, f in data.items() if len(f[f.index >= "2005-01-01"]) >= 400}
spy = data["SPY"].Close
spy_up = spy > spy.rolling(200).mean()
rows = []
for th, reg, ex, mh in itertools.product((5, 10, 15), ("all", "spy>200"), ("站上5日線", "RSI2>70", "收紅"), (None, 10)):
    trades, pnl = [], []
    for t, f in data.items():
        c = f.Close
        r2 = rsi(c, 2)
        cond = (c > c.rolling(200).mean()) & (r2 < th)
        if reg == "spy>200":
            cond &= spy_up.reindex(c.index).ffill().fillna(False)
        exit_ = {"站上5日線": c > c.rolling(5).mean(), "RSI2>70": r2 > 70, "收紅": c > c.shift(1)}[ex]
        ts = simulate(f, first(cond).to_numpy(), 1, exit_.fillna(False).to_numpy(), atr(f).to_numpy(), max_hold=mh, fee=FEE, fund=FUND)
        drift = float(np.log(c).diff().mean())
        for x in ts:
            x["tk"], x["excess"] = t, x["ret"] - (np.exp(drift * x["hold"]) - 1)
        trades += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    s = stats(trades)
    ex_ = np.array([x["excess"] for x in trades])
    pio = [x["ret"] for x in trades if x["tk"] in PIONEX]
    rows.append({"rsi<": th, "regime": reg, "exit": ex, "max": mh, "n": s["n"], "win": s["win"], "avg": s["avg"], "pf": s["pf"], "hold": s["hold"],
                 **curve_stats(P, 252), "sh1": curve_stats(P[P.index < "2016-01-01"], 252)["sharpe"], "sh2": curve_stats(P[P.index >= "2016-01-01"], 252)["sharpe"],
                 "excess": ex_.mean(), "ex_t": ex_.mean() / (ex_.std(ddof=1) / np.sqrt(len(ex_))), "pio_n": len(pio), "pio_avg": np.mean(pio)})
    print(rows[-1]["rsi<"], reg, ex, mh, round(rows[-1]["sharpe"], 3), flush=True)
R = pd.DataFrame(rows)
R.to_pickle(Path(__file__).parent / "data" / "r5.pkl")
pd.set_option("display.width", 240)
print(R.sort_values("sharpe", ascending=False).round(4).to_string(index=False))
