"""R38: the graded US RSI(2) dip's evidence under the stricter test of r37: its trades cluster on market selloff days
(one grading point is SPY's own RSI(2) under 30), so per-trade t overstates it. Live rule (r20e exit: the first close
above the prior day's high; score >= 2, no one-day drop over 2.5 ATR), 0.16% costs + 10%/yr funding. Per trade, then
t clustered by signal day and by month, on raw returns and SPY-adjusted ones (SPY over the same closes). Design set
by half, out of sample 1995-2004, Pionex-only names. Usage: python research/r38_rsi2_clustered.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r34b_ibs_filter as K  # noqa: E402  (the live rule's trades, with the signal's score)

D = Path(__file__).parent / "data"


def tc(x) -> float:
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 else float("nan")


def table(T: pd.DataFrame, spy: pd.Series) -> pd.DataFrame:
    c = spy
    T = T.copy()
    T["t_exit"] = [r.f.index[r.j] for r in T.itertuples()]
    T["mkt"] = [float(c.reindex([e]).iloc[0] / c.reindex([t]).iloc[0] - 1) if t in c.index and e in c.index else np.nan
                for t, e in zip(T.t, T.t_exit)]
    T["abn"] = T.ret - T.mkt
    out = []
    for s, g in T.groupby("set"):
        day = g.groupby(g.t.dt.normalize())[["ret", "abn"]].mean()
        mon = g.groupby(g.t.dt.to_period("M"))[["ret", "abn"]].mean()
        out.append({"set": s, "n": len(g), "days": len(day), "months": len(mon), "avg": g.ret.mean(), "abn": g.abn.mean(), "win": (g.ret > 0).mean(),
                    "t_trade": tc(g.ret), "t_day": tc(day.ret), "t_month": tc(mon.ret), "t_abn_trade": tc(g.abn), "t_abn_day": tc(day.abn),
                    "t_abn_month": tc(mon.abn)})
    return pd.DataFrame(out)


if __name__ == "__main__":
    US = K.B.US
    old = pd.read_pickle(D / "us_old.pkl")
    sets = {"design": (US, "2005-01-01", US["SPY"].Close), "OOS 1995-04": (old, "1995-01-01", old["SPY"].Close),
            "Pionex-only": ({**pd.read_pickle(D / "us_pionex_long.pkl"), "SPY": US["SPY"]}, "2011-01-01", US["SPY"].Close)}
    parts = []
    for nm, (data, start, spy) in sets.items():
        T = pd.DataFrame([x for x in K.trades(data, start) if x["score"] >= 2 and not x["news"]])
        T["set"] = np.where(T.t < "2015-01-01", "design 2005-14", "design 2015-26") if nm == "design" else nm
        parts.append(table(T, spy))
    pd.set_option("display.width", 240)
    print("graded RSI(2) dips, live exit: t per trade, clustered by signal day and by month; raw and SPY-adjusted (abn)")
    print(pd.concat(parts).round(4).to_string(index=False))
