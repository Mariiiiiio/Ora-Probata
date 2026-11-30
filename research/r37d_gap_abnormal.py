"""R37d: the standard test for gap drift: return over the same 15 sessions minus SPY's (market-adjusted abnormal return),
month-clustered, for the live earnings-gap rule and the news gaps of r37. r37's "excess over the stock's own drift"
subtracted a full-period mean that contains the future and the gaps themselves; market adjustment has neither problem
(survivor stocks still beat the market on average, so the stock's trailing-year abnormal return is shown as a
baseline too). Usage: python research/r37d_gap_abnormal.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r37_news_gaps as N  # noqa: E402

D = Path(__file__).parent / "data"
US = pd.read_pickle(D / "us.pkl")
SPY = US["SPY"]


def abnormal(T: pd.DataFrame, data: dict) -> pd.DataFrame:
    rows = []
    so, sc = SPY.Open, SPY.Close
    for r in T.itertuples():
        f = data[r.sym]
        k = f.index.get_loc(r.t)
        if k + N.DAYS - 1 >= len(f) or r.t not in so.index:
            continue
        end = f.index[k + N.DAYS - 1]
        if end not in sc.index:
            continue
        mkt = sc.loc[end] / so.loc[r.t] - 1
        # the stock's own market-adjusted 15-session move over the year before (no look-ahead): its momentum baseline
        c = f.Close.iloc[max(0, k - 252):k]
        s = sc.reindex(c.index).ffill()
        base = float(((c.shift(-N.DAYS) / c - 1) - (s.shift(-N.DAYS) / s - 1)).mean()) if len(c) > 60 else np.nan
        rows.append({**r._asdict(), "abn": r.ret - r.side * mkt, "base": base})
    return pd.DataFrame(rows)


if __name__ == "__main__":
    E, PLn, EP = pd.read_pickle(D / "earnings.pkl"), pd.read_pickle(D / "us_pionex_long.pkl"), pd.read_pickle(D / "earnings_pionex.pkl")
    T = pd.concat([abnormal(pd.DataFrame(N.trades(US, E, "2013-06-01", "design")), US),
                   abnormal(pd.DataFrame(N.trades(PLn, EP, "2013-06-01", "Pionex-only")), PLn)])
    T.loc[T.set == "design", "set"] = np.where(T[T.set == "design"].t < "2020-01-01", "design 2013-19", "design 2020-26")
    T = T[(T.side > 0) & ((T.gap >= 0.10) | ((T.gap >= 0.07) & T.up60))]  # the live rule's gap-ups
    tc = lambda s: s.mean() / (s.std(ddof=1) / np.sqrt(len(s))) if len(s) > 2 else float("nan")
    out = []
    for (k, s), g in list(T.groupby(["kind", "set"])) + [((k, "all sets"), g) for k, g in T.groupby("kind")]:
        m = g.groupby(g.t.dt.to_period("M"))[["ret", "abn", "base"]].mean()
        out.append({"kind": k, "set": s, "n": len(g), "months": len(m), "ret": g.ret.mean(), "abn": g.abn.mean(), "t_abn_month": tc(m.abn),
                    "baseline_abn": g.base.mean(), "abn_minus_base": (g.abn - g.base).mean(), "t_month_vs_base": tc((m.abn - m.base).dropna())})
    pd.set_option("display.width", 220)
    print("live earnings-gap rule's gap-ups, 15 sessions from the open: market-adjusted (abn) and vs the stock's own prior-year baseline")
    print(pd.DataFrame(out).round(4).to_string(index=False))
