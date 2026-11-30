"""R34: two well-known US index edges not tested yet, checked the way the plans are (both halves, out of sample, costs and
Pionex funding):
1. Turn of the month (Ariel 1987, McConnell & Xu 2008): buy the close of the last trading day of the month (or the one
   before), sell the close of the 3rd trading day of the next month. On SPY, QQQ, IWM, DIA.
2. IBS = (close - low) / (high - low): a close near the day's low tends to bounce the next day on indexes. Standalone
   on the four ETFs (buy IBS < 0.2, sell the next close), and as a filter on the graded RSI(2) dips (does a low IBS at the
   signal close add to the 2-3 point dips, or rescue the 0-1 point ones?).
Costs: 0.16% round trip, funding 10%/yr for longs (r25: SPYX 7%, QQQX 12%). Usage: python research/r34_us_calendar.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
COST, FUND = 0.0016, 0.10 / 365
US = pd.read_pickle(D / "us.pkl")
OLD = pd.read_pickle(D / "us_old.pkl")
IDX = ["SPY", "QQQ", "IWM", "DIA"]


def joined(t: str) -> pd.DataFrame:
    """1994-2026 daily bars: us_old up to 2003, us.pkl from 2004."""
    a, b = OLD.get(t), US.get(t)
    if a is None:
        return b
    return pd.concat([a[a.index < b.index[0]], b])


def tstat(x: np.ndarray) -> float:
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 and x.std() > 0 else 0.0


def tom(f: pd.DataFrame, enter: int, leave: int) -> pd.DataFrame:
    """Buy the close of trading day `enter` of the month's end (-1 = last day, -2 = the day before), sell the close of
    trading day `leave` of the next month (1 = first day). Calendar days held decide the funding."""
    c = f.Close
    m = pd.Series(c.index.to_period("M"), index=c.index)
    pos_end = m.groupby(m).cumcount(ascending=False)  # 0 = last trading day of the month
    pos_start = m.groupby(m).cumcount()  # 0 = first trading day
    rows = []
    idx = c.index
    for i in np.flatnonzero(pos_end.to_numpy() == -enter - 1):
        j = i + (-enter - 1) + leave  # the last day of the month is i + (-enter - 1); then `leave` more trading days
        if j >= len(c) or pos_start.iloc[j] != leave - 1:
            continue
        days = (idx[j] - idx[i]).days
        rows.append({"t": idx[i], "ret": c.iloc[j] / c.iloc[i] - 1 - COST - FUND * days, "hold": j - i, "days": days})
    return pd.DataFrame(rows)


def drift_same_hold(f: pd.DataFrame, hold: int) -> float:
    """The average `hold`-day return over all days, with the same costs: what any random entry earned."""
    c = f.Close.to_numpy(float)
    r = c[hold:] / c[:-hold] - 1
    return float(r.mean() - COST - FUND * hold * 7 / 5)


def period(t: pd.Series) -> pd.Series:
    return pd.Series(np.where(t < "2004-01-01", "1994-03 OOS", np.where(t < "2015-01-01", "2004-14", "2015-26")), index=t.index)


def ibs_alone(f: pd.DataFrame, th: float = 0.2, trend: bool = False) -> pd.DataFrame:
    o, h, l, c = (f[k] for k in ("Open", "High", "Low", "Close"))
    ibs = (c - l) / (h - l).replace(0, np.nan)
    sig = ibs < th
    if trend:
        sig &= c > c.rolling(200).mean()
    nxt = c.shift(-1) / c - 1
    days = pd.Series((c.index[1:] - c.index[:-1]).days, index=c.index[:-1]).reindex(c.index)
    x = pd.DataFrame({"t": c.index, "ret": (nxt - COST - FUND * days).to_numpy(), "sig": sig.to_numpy()}).dropna()
    return x[x.sig]


def rsi2_trades(data: dict, start: str) -> pd.DataFrame:
    """The live RSI(2) rule (r20e): RSI(2) < 5, above the 200-day, SPY above its 200-day, out at the first close above
    the prior day's high; scored by r20b's three facts; IBS at the signal close attached."""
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
        ibs = ((c - f.Low) / (f.High - f.Low).replace(0, np.nan)).to_numpy()
        ex = (c > f.High.shift(1)).to_numpy()
        for x in simulate(f, first(cond).to_numpy(), 1, ex, an, fee=COST / 2, fund=FUND):
            i = x["i"]
            if x["t"] < pd.Timestamp(start):
                continue
            score = int(sr2.iloc[i] < 30) + int(above.iloc[i] > 0.06) + int(r5a.iloc[i] <= -2.5)
            out.append({"t": x["t"], "mk": t, "ret": x["ret"], "hold": x["hold"], "score": score, "news": bool(drop.iloc[i] < -2.5),
                        "ibs": ibs[i], "atrp": an[i] / c.iloc[i]})
    return pd.DataFrame(out)


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    print("== 1. turn of the month (net of 0.16% and 10%/yr funding) ==")
    rows = []
    for t in IDX:
        f = joined(t)
        for enter, leave in ((-1, 3), (-2, 3), (-1, 2), (-1, 4)):
            x = tom(f, enter, leave)
            x["period"] = period(x.t)
            for p, g in x.groupby("period"):
                fb = f[(f.index >= g.t.min()) & (f.index <= g.t.max())]
                rows.append({"etf": t, "rule": f"{enter}→+{leave}", "period": p, "n": len(g), "avg": g.ret.mean(), "win": (g.ret > 0).mean(),
                             "t": tstat(g.ret.to_numpy()), "random_same_hold": drift_same_hold(fb, int(g.hold.median()))})
    R = pd.DataFrame(rows)
    R["edge"] = R.avg - R.random_same_hold
    print(R.round(4).to_string(index=False))

    print("\n== 2a. IBS < 0.2 alone, next-day close (net) ==")
    rows = []
    for t in IDX:
        f = joined(t)
        for th, tr in ((0.2, False), (0.2, True), (0.1, True)):
            x = ibs_alone(f, th, tr)
            x["period"] = period(x.t)
            for p, g in x.groupby("period"):
                rows.append({"etf": t, "rule": f"ibs<{th}{' +200d' if tr else ''}", "period": p, "n": len(g), "avg": g.ret.mean(),
                             "win": (g.ret > 0).mean(), "t": tstat(g.ret.to_numpy())})
    print(pd.DataFrame(rows).round(4).to_string(index=False))

    print("\n== 2b. IBS at the RSI(2) signal close, live exit (prior high), no-news trades ==")
    new = {k: f[f.index >= "2004-01-01"] for k, f in US.items() if len(f) >= 400}
    A = rsi2_trades(new, "2005-01-01")
    A["period"] = np.where(A.t < "2015-01-01", "2005-14", "2015-26")
    O = rsi2_trades(OLD, "1995-01-01")
    O["period"] = "1995-04 OOS"
    PL = pd.read_pickle(D / "us_pionex_long.pkl")
    PL = {k: f for k, f in PL.items() if len(f) >= 400}
    PL["SPY"] = US["SPY"]
    P = rsi2_trades(PL, "2011-01-01")
    P = P[P.mk != "SPY"]
    P["period"] = "Pionex-only 2011-26"
    T = pd.concat([A, O, P])
    T = T[~T.news].copy()
    T["grade"] = np.where(T.score >= 2, "2-3 pts", "0-1 pts")
    T["ibs_b"] = pd.cut(T.ibs, [-0.01, 0.1, 0.25, 0.5, 1.01], labels=["<0.1", "0.1-0.25", "0.25-0.5", ">0.5"])
    g = T.groupby(["grade", "period", "ibs_b"], observed=True).agg(n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()),
                                                                   t=("ret", lambda x: tstat(x.to_numpy())))
    print(g.round(4).to_string())
    print("\nshare of graded trades with IBS < 0.25:", round(float((T[T.score >= 2].ibs < 0.25).mean()), 3))
