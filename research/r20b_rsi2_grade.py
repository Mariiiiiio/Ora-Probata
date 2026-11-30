"""R20b: grade the US RSI(2) dip by facts known at the signal close (r20): the market dipped too (SPY RSI(2) < 30),
the stock is well above its 200-day (> 6%), the 5-day drop is deep (at least 2.5 ATR). Checked per trade in 2005-15,
2016-26 and out of sample 1995-2004 (never used in the design), then in the US budget with earnings gaps (one grade,
2013-2026). Usage: python research/r20b_rsi2_grade.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
TH = {"spy": 30, "above": 0.06, "r5a": -2.5}


def signals(data: dict, start: str) -> list:
    spy = data["SPY"].Close
    spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    out = []
    for t, f in data.items():
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
        drop = (c - c.shift(1)) / a.shift(1)
        above = c / c.rolling(200).mean() - 1
        r5a = (c / c.shift(5) - 1) / (a / c)
        sr2 = spy_r2.reindex(c.index).ffill()
        drift = float(np.log(c).diff().mean())
        for x in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an, fee=FEE, fund=FUND):
            i = x["i"]
            if x["t"] < pd.Timestamp(start):
                continue
            m, ab, d5 = sr2.iloc[i] < TH["spy"], above.iloc[i] > TH["above"], r5a.iloc[i] <= TH["r5a"]
            out.append({**x, "mk": t, "f": f, "news": drop.iloc[i] < -2.5, "score": int(m) + int(ab) + int(d5), "m": m, "ab": ab, "d5": d5,
                        "atrp": an[i] / c.iloc[i], "dist": 3 * an[i] / c.iloc[i], "excess": x["ret"] - (np.exp(drift * x["hold"]) - 1)})
    return out


new = {k: f[f.index >= "2004-01-01"] for k, f in pd.read_pickle(D / "us.pkl").items()}
new = {k: f for k, f in new.items() if len(f) >= 400}
S = pd.DataFrame([{k: v for k, v in x.items() if k != "f"} for x in signals(new, "2005-01-01")])
S["period"] = np.where(S.t < "2016-01-01", "2005-15", "2016-26")
O = pd.DataFrame([{k: v for k, v in x.items() if k != "f"} for x in signals(pd.read_pickle(D / "us_old.pkl"), "1995-01-01")])
O["period"] = "1995-04 OOS"
A = pd.concat([S, O])
A["rn"] = A.ret / A.atrp
pd.set_option("display.width", 220)
for nm, g in (("not news", A[~A.news]), ("news (C)", A[A.news])):
    print(f"\n{nm}: per trade by score (avg %, return per ATR, win, n)")
    t = g.groupby(["period", "score"]).agg(n=("ret", "size"), avg=("ret", "mean"), rn=("rn", "mean"), win=("ret", lambda x: (x > 0).mean()),
                                           excess=("excess", "mean")).round(4)
    print(t.to_string())
print("\neach condition alone (not news): rn when true / false")
g = A[~A.news]
for k in ("m", "ab", "d5"):
    print(k, g.groupby(["period", k]).rn.mean().unstack().round(3).to_dict("index"))
