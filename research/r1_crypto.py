"""R1: how should a trader act on the crypto trend vote (close vs its 20/50/100-day averages)?
Entry when the vote turns fully long (+1) or fully short (-1); grid over exits, stops, targets and trailing stops.
Coins: 58 from Yahoo, including ones that faded or died. Usage: python research/r1_crypto.py"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
NOW = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK", "AVAX", "DOT", "LTC", "BCH", "TRX", "SUI", "HYPE", "UNI", "XMR",
       "ZEC", "NEAR", "ICP"]
FEE, FUND = 0.0007, 0.10 / 365


def vote(c: pd.Series) -> pd.Series:
    return sum(np.sign(c / c.rolling(n).mean() - 1) for n in (20, 50, 100)) / 3


EXITS = {"X1 跌破兩條線": lambda v, s: (v <= 0) if s > 0 else (v >= 0),
         "X2 跌破任一條": lambda v, s: (v < 1) if s > 0 else (v > -1),
         "X3 全部跌破": lambda v, s: (v <= -1) if s > 0 else (v >= 1)}
SL = [None, 1.5, 2.0, 3.0, 4.0]
TP = [(None, 0.0), (1.0, 0.5), (2.0, 0.5), (3.0, 0.5), (2.0, 0.0), (3.0, 0.0)]  # (target R, fraction taken; 0 = all)
TRAIL = [None, 3.0, 5.0]


def run(data: dict, sides=(1, -1), start="2017-01-01"):
    rows = []
    prep = {}
    for name, f in data.items():
        f = f[f.index >= start]
        if len(f) < 300:
            continue
        v = vote(f.Close)
        a = atr(f).to_numpy()
        prep[name] = (f, v, a)
    for (xn, xf), sl, (tp, part), tr, side in itertools.product(EXITS.items(), SL, TP, TRAIL, sides):
        if tp is not None and part == 0 and tr is not None:
            continue  # all-out at the target never reaches a trailing stop's job
        trades, pnl = [], []
        for name, (f, v, a) in prep.items():
            ent = ((v == side) & (v.shift(1) != side)).to_numpy() if side > 0 else ((v == -1) & (v.shift(1) != -1)).to_numpy()
            ex = xf(v, side).to_numpy()
            ts = simulate(f, ent, side, ex, a, sl=sl, tp=tp, part=part, trail=tr, fee=FEE, fund=FUND)
            for t in ts:
                t["coin"] = name
            trades += ts
            pnl.append(daily_pnl(f, ts, gross=True))
        P = book(pnl)
        s = stats(trades)
        cs = curve_stats(P)
        h1, h2 = P[P.index < "2022-01-01"], P[P.index >= "2022-01-01"]
        rows.append({"side": side, "exit": xn, "sl": sl, "tp": tp, "part": part, "trail": tr, **s, **cs,
                     "sh1": curve_stats(h1)["sharpe"], "sh2": curve_stats(h2)["sharpe"],
                     "now_avg": float(np.mean([t["ret"] for t in trades if t["coin"] in NOW])) if trades else 0.0})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    data = pd.read_pickle(D / "crypto.pkl")
    R = run(data)
    R.to_pickle(D / "r1.pkl")
    pd.set_option("display.width", 250, "display.max_columns", 30, "display.max_rows", 400)
    cols = ["side", "exit", "sl", "tp", "part", "trail", "n", "win", "avg", "avg_r", "pf", "hold", "sharpe", "sh1", "sh2", "mdd", "now_avg"]
    for side in (1, -1):
        X = R[R.side == side].sort_values("sharpe", ascending=False)
        print(f"\n=== side {side}: top 25 by Sharpe ===")
        print(X[cols].head(25).round(3).to_string(index=False))
        base = X[(X.sl.isna()) & (X.tp.isna()) & (X.trail.isna())]
        print(f"\n--- side {side}: signal exit only (no stop/target/trail) ---")
        print(base[cols].round(3).to_string(index=False))
