"""R6: (a) RSI(2) dip-buying on crypto in uptrends (close above its 200-day, BTC above its 200-day), exits as in R5;
(b) US RSI(2) dips split by the size of the drop that caused them (a news-sized drop of more than 2.5 ATR vs an
ordinary pullback). Usage: python research/r6_dips.py"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE as CFEE, FUND as CFUND  # noqa: E402
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
pd.set_option("display.width", 220)


def run(data, cond_fn, exit_fn, fee, fund, ann, max_hold=None, split="2022-01-01"):
    trades, pnl = [], []
    for k, f in data.items():
        cond, ex = cond_fn(k, f), exit_fn(k, f)
        ts = simulate(f, first(cond).to_numpy(), 1, ex.fillna(False).to_numpy(), atr(f).to_numpy(), max_hold=max_hold, fee=fee, fund=fund)
        drift = float(np.log(f.Close).diff().mean())
        for x in ts:
            x["excess"] = x["ret"] - (np.exp(drift * x["hold"]) - 1)
        trades += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    s = stats(trades)
    ex_ = np.array([x["excess"] for x in trades]) if trades else np.array([0.0])
    return {"n": s.get("n", 0), "win": s.get("win"), "avg": s.get("avg"), "pf": s.get("pf"), "hold": s.get("hold"), **curve_stats(P, ann),
            "sh1": curve_stats(P[P.index < split], ann)["sharpe"], "sh2": curve_stats(P[P.index >= split], ann)["sharpe"],
            "excess": float(ex_.mean()), "ex_t": float(ex_.mean() / (ex_.std(ddof=1) / np.sqrt(len(ex_)))) if len(ex_) > 2 else 0.0}


# (a) crypto
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
btc_up = btc > btc.rolling(200).mean()
rows = []
for th, ex in itertools.product((5, 10, 20), ("站上5日線", "RSI2>70")):
    cond = lambda k, f, th=th: (f.Close > f.Close.rolling(200).mean()) & (rsi(f.Close, 2) < th) & btc_up.reindex(f.index).ffill().fillna(False)
    exit_ = lambda k, f, ex=ex: (f.Close > f.Close.rolling(5).mean()) if ex == "站上5日線" else (rsi(f.Close, 2) > 70)
    rows.append({"rsi<": th, "exit": ex, **run(cr, cond, exit_, CFEE, CFUND, 365)})
print("(a) crypto RSI(2) dips in uptrends (58 coins, 2017-2026)")
print(pd.DataFrame(rows).round(4).to_string(index=False))

# (b) US: dips by the size of the signal day's drop
us = {k: f[f.index >= "2005-01-01"] for k, f in pd.read_pickle(D / "us.pkl").items() if len(f[f.index >= "2005-01-01"]) >= 400}
spy = us["SPY"].Close
spy_up = spy > spy.rolling(200).mean()
rows = []
for nm, keep in (("全部", lambda r: r > -9), ("跌幅≤1.5ATR", lambda r: r >= -1.5), ("1.5-2.5ATR", lambda r: (r < -1.5) & (r >= -2.5)), ("跌幅>2.5ATR", lambda r: r < -2.5)):
    def cond(k, f, keep=keep):
        c, a = f.Close, atr(f)
        drop = (c - c.shift(1)) / a.shift(1)
        return (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False) & keep(drop)
    rows.append({"signal day": nm, **run(us, cond, lambda k, f: f.Close > f.Close.rolling(5).mean(), FEE, FUND, 252, split="2016-01-01")})
print("\n(b) US RSI(2) < 5 dips by the size of the signal day's drop (in ATR of the day before)")
print(pd.DataFrame(rows).round(4).to_string(index=False))
