"""R2: US stock signals as trades on Pionex stock perps (24/7, long or short), with stop / target / trailing grids.
119 large US stocks and ETFs from Yahoo, 2005-2026 (today's names: survivorship flatters the long side).
Costs: 0.08% per side, funding 5%/yr paid by longs (half received by shorts).
Control: the same stock held for the same days from a random date ("excess" = trade - stock's average drift x days),
and SPY over the same days ("vs_spy")."""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
FEE, FUND = 0.0008, 0.05 / 365
PIONEX = ["SPY", "QQQ", "AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "TSM", "NFLX", "PLTR", "COIN",
          "MSTR", "MU", "LITE", "CRCL", "SLV", "USO"]


def rsi(c, n):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def first(x: pd.Series) -> pd.Series:
    x = x.fillna(False).astype(bool)
    return x & ~x.shift(1, fill_value=False)


def families(F: pd.DataFrame) -> dict:
    """name -> (side, entry bool Series, {exit name: exit bool Series})"""
    c = F.Close
    m = {n: c.rolling(n).mean() for n in (5, 20, 50, 100, 150, 200)}
    v = sum(np.sign(c / m[n] - 1) for n in (20, 50, 100)) / 3
    a = atr(F)
    vr = F.Volume / F.Volume.rolling(50).mean()
    hi55, lo55 = c.rolling(55).max().shift(1), c.rolling(55).min().shift(1)
    lo20, hi20 = c.rolling(20).min().shift(1), c.rolling(20).max().shift(1)
    up = (c > m[200]) & (m[50] > m[200])
    r2, r14 = rsi(c, 2), rsi(c, 14)
    return {
        "vote+1": (1, first(v == 1), {"破任一線": v < 1, "破兩線": v <= 0}),
        "vote-1": (-1, first(v == -1), {"破任一線": v > -1, "破兩線": v >= 0}),
        "突破55日高": (1, first((c > hi55) & (vr >= 1.3)), {"破20日低": c < lo20, "破20日線": c < m[20]}),
        "跌破55日低": (-1, first((c < lo55) & (c < m[200])), {"破20日高": c > hi20, "站上20日線": c > m[20]}),
        "多頭回檔": (1, first(up & (c <= m[20]) & (c >= m[50] - 0.5 * a) & (r14 < 50)), {"破50日線": c < m[50], "站上20日線": c > m[20]}),
        "RSI2超賣": (1, first((c > m[200]) & (r2 < 10)), {"站上5日線": c > m[5], "破200日線": c < m[200]}),
        "站上150日線": (1, first(c > m[150]), {"破150日線": c < m[150]}),
    }


SL = [None, 1.5, 2.0, 3.0]
TP = [(None, 0.0), (1.0, 0.0), (2.0, 0.0), (2.0, 0.5), (3.0, 0.5)]
TRAIL = [None, 3.0]


def run(data: dict, spy: pd.Series):
    prep = {}
    for t, F in data.items():
        F = F[F.index >= "2005-01-01"]
        if len(F) < 400:
            continue
        prep[t] = (F, atr(F).to_numpy(), families(F), float(np.log(F.Close).diff().mean()))
    spy_l = np.log(spy)
    names = list(next(iter(prep.values()))[2])
    rows = []
    for fam in names:
        side = next(iter(prep.values()))[2][fam][0]
        exits = list(next(iter(prep.values()))[2][fam][2])
        for xn, sl, (tp, part), tr in itertools.product(exits, SL, TP, TRAIL):
            if tp is not None and part == 0 and tr is not None:
                continue
            trades, pnl = [], []
            for t, (F, a, fams, drift) in prep.items():
                _, ent, ex = fams[fam]
                ts = simulate(F, ent.to_numpy(), side, ex[xn].fillna(False).to_numpy(), a, sl=sl, tp=tp, part=part, trail=tr,
                              fee=FEE, fund=FUND)
                idx = F.index
                for x in ts:
                    x["tk"] = t
                    x["excess"] = x["ret"] - side * (np.exp(drift * x["hold"]) - 1)
                    s0, s1 = spy_l.asof(idx[x["i"]]), spy_l.asof(idx[x["j"]])
                    x["vs_spy"] = x["ret"] - side * (np.exp(s1 - s0) - 1)
                trades += ts
                pnl.append(daily_pnl(F, ts, gross=True))
            P = book(pnl)
            s = stats(trades)
            ex_ = np.array([x["excess"] for x in trades])
            vs = np.array([x["vs_spy"] for x in trades])
            rows.append({"fam": fam, "side": side, "exit": xn, "sl": sl, "tp": tp, "part": part, "trail": tr, **s, **curve_stats(P, 252),
                         "sh1": curve_stats(P[P.index < "2016-01-01"], 252)["sharpe"], "sh2": curve_stats(P[P.index >= "2016-01-01"], 252)["sharpe"],
                         "excess": float(ex_.mean()), "ex_t": float(ex_.mean() / (ex_.std(ddof=1) / np.sqrt(len(ex_)))) if len(ex_) > 2 else 0,
                         "vs_spy": float(vs.mean()), "pio_avg": float(np.mean([x["ret"] for x in trades if x["tk"] in PIONEX] or [0]))})
            print(fam, xn, sl, tp, part, tr, round(rows[-1]["sharpe"], 3), flush=True)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    data = pd.read_pickle(D / "us.pkl")
    R = run(data, data["SPY"].Close)
    R.to_pickle(D / "r2.pkl")
