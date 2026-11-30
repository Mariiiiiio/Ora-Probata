"""R37c: r37 found that shorting non-earnings gap-downs lost ~5% a trade (the stocks rebounded). Is BUYING them an edge,
or the survivor stocks' drift? Bought at the open after a news gap-down of 7%+, held 15 sessions with no near stop
(like the dips: 3 ATR disaster line), 0.16% costs: per trade, excess over the stock's own 15-session drift, and
month-clustered t; design set by half, Pionex-only names, and out of sample 1995-2004 (no report dates there: every
gap-down, earnings or not). Usage: python research/r37c_news_gapdown_long.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r37_news_gaps as N  # noqa: E402

D = Path(__file__).parent / "data"


def longs(data: dict, E: dict | None, start: str, label: str) -> list:
    rows = []
    for t, f in data.items():
        f = f[f.index >= start]
        if len(f) < 300:
            continue
        rep = E.get(t) if E is not None else None
        if E is not None and (rep is None or not len(rep)):
            continue
        earn = N.reaction_days(f, rep.index) if rep is not None else set()
        spans = N.windows(rep.index) if rep is not None else [(f.index[0], f.index[-1])]
        o, c = f.Open.to_numpy(float), f.Close.to_numpy(float)
        drift = float(np.nanmean(c[N.DAYS:] / c[:-N.DAYS] - 1))
        for k in range(61, len(c) - N.DAYS):
            g = o[k] / c[k - 1] - 1
            if g > -0.07 or f.index[k] in earn or not any(s <= f.index[k] <= e for s, e in spans):
                continue
            ret = c[k + N.DAYS - 1] / o[k] - 1 - N.COST
            rows.append({"set": label, "t": f.index[k], "sym": t, "gap": g, "ret": ret, "excess": ret - drift})
    return rows


if __name__ == "__main__":
    US, E = pd.read_pickle(D / "us.pkl"), pd.read_pickle(D / "earnings.pkl")
    T = pd.DataFrame(longs(US, E, "2013-06-01", "design") + longs(pd.read_pickle(D / "us_pionex_long.pkl"), pd.read_pickle(D / "earnings_pionex.pkl"), "2013-06-01", "Pionex-only")
                     + longs(pd.read_pickle(D / "us_old.pkl"), None, "1995-01-01", "OOS 1995-04 (any gap)"))
    T.loc[T.set == "design", "set"] = np.where(T[T.set == "design"].t < "2020-01-01", "design 2013-19", "design 2020-26")
    tc = lambda s: s.mean() / (s.std(ddof=1) / np.sqrt(len(s))) if len(s) > 2 else float("nan")
    out = []
    for s, g in T.groupby("set"):
        m = g.groupby(g.t.dt.to_period("M"))[["ret", "excess"]].mean()
        out.append({"set": s, "n": len(g), "months": len(m), "avg": g.ret.mean(), "win": (g.ret > 0).mean(), "excess": g.excess.mean(),
                    "t_month": tc(m.ret), "t_month_excess": tc(m.excess), "worst": g.ret.min()})
    pd.set_option("display.width", 200)
    print("buy news gap-downs of 7%+ at the open, hold 15 sessions")
    print(pd.DataFrame(out).round(4).to_string(index=False))
