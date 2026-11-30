"""R37: opening gaps WITHOUT an earnings report (M&A, FDA, guidance, upgrades, index news): do they drift like the
earnings gaps (PEAD, +3.2% a trade over 15 sessions)? Literature is mixed: moves on public news tend to continue,
moves without identifiable news tend to reverse (Chan 2003). Same rule as the live earnings-gap plan: bought at the
open, 2.5 ATR stop, out after 15 sessions, 0.16% costs (funding shown separately: ~10%/yr for longs on Pionex).
Gaps are classified only inside each stock's span of known report dates, with no hole longer than 120 days, and a
gap within one session of a report counts as an earnings gap. Design set (us.pkl, 2014-2026) by half, and the
Pionex-only names (us_pionex_long.pkl with earnings_pionex.pkl). Usage: python research/r37_news_gaps.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
COST, FUND, DAYS, STOP = 0.0016, 0.10 / 365, 15, 2.5


def windows(rep: pd.DatetimeIndex) -> list:
    """(start, end) spans where the report record has no hole over 120 days."""
    r = sorted(rep.tz_convert("America/New_York").tz_localize(None))
    if not r:
        return []
    out, a = [], r[0]
    for x, y in zip(r, r[1:]):
        if (y - x).days > 120:
            out.append((a, x + pd.Timedelta(days=100)))
            a = y
    out.append((a, r[-1] + pd.Timedelta(days=100)))
    return out


def reaction_days(f: pd.DataFrame, rep: pd.DatetimeIndex) -> set:
    """Sessions an earnings report could move at the open (the session after an evening report, the same session for
    a morning one), padded one session both ways."""
    idx, out = f.index, set()
    for ts in rep.tz_convert("America/New_York"):
        d = pd.Timestamp(ts.date())
        k = idx.searchsorted(d + pd.Timedelta(days=1)) if ts.hour >= 16 else idx.searchsorted(d)
        for m in (k - 1, k, k + 1):
            if 0 <= m < len(idx):
                out.add(idx[m])
    return out


def trades(data: dict, E: dict, start: str, label: str) -> list:
    rows = []
    for t, f in data.items():
        rep = E.get(t)
        if rep is None or not len(rep) or len(f) < 300:
            continue
        rep = rep.index if hasattr(rep, "index") else pd.DatetimeIndex(rep)
        f = f[f.index >= start]
        if len(f) < 100:
            continue
        o, h, l, c = (f[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        a = atr(f).to_numpy()
        ma60 = f.Close.rolling(60).mean().shift(1).to_numpy()
        earn = reaction_days(f, rep)
        spans = windows(rep)
        idx = f.index
        drift = float(np.nanmean(c[DAYS:] / c[:-DAYS] - 1))  # the stock's average 15-session move: what any entry earned
        for k in range(61, len(c) - DAYS):
            if not np.isfinite(a[k - 1]) or c[k - 1] <= 0:
                continue
            g = o[k] / c[k - 1] - 1
            if abs(g) < 0.05:
                continue
            if not any(s <= idx[k] <= e for s, e in spans):
                continue  # outside the known report record: cannot tell an earnings gap from a news gap
            kind = "earnings" if idx[k] in earn else "news"
            side = 1 if g > 0 else -1
            stop = o[k] - side * STOP * a[k - 1]
            j, px, why = k + DAYS - 1, c[k + DAYS - 1], "time"
            for m in range(k, k + DAYS):
                if m > k and (o[m] <= stop if side > 0 else o[m] >= stop):
                    j, px, why = m, o[m], "stop"
                    break
                if (l[m] <= stop) if side > 0 else (h[m] >= stop):
                    j, px, why = m, stop, "stop"
                    break
            ret = side * (px / o[k] - 1) - COST
            rows.append({"set": label, "t": idx[k], "sym": t, "kind": kind, "gap": g, "side": side, "up60": c[k - 1] > ma60[k],
                         "ret": ret, "ret_fund": ret - side * FUND * (idx[j] - idx[k]).days, "excess": ret - side * drift, "why": why})
    return rows


def tstat(x) -> float:
    x = np.asarray(x, float)
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 else float("nan")


if __name__ == "__main__":
    US = {k: f for k, f in pd.read_pickle(D / "us.pkl").items()}
    E = pd.read_pickle(D / "earnings.pkl")
    PL = pd.read_pickle(D / "us_pionex_long.pkl")
    EP = pd.read_pickle(D / "earnings_pionex.pkl")
    T = pd.DataFrame(trades(US, E, "2013-06-01", "design") + trades(PL, EP, "2013-06-01", "Pionex-only"))
    T.loc[T.set == "design", "set"] = np.where(T[T.set == "design"].t < "2020-01-01", "design 2013-19", "design 2020-26")
    T["bucket"] = pd.cut(T.gap, [-1, -0.10, -0.07, -0.05, 0.05, 0.07, 0.10, 5], labels=["<-10%", "-10..-7%", "-7..-5%", "x", "5-7%", "7-10%", ">=10%"])
    pd.set_option("display.width", 220)
    agg = lambda g: pd.Series({"n": len(g), "avg": g.ret.mean(), "t": tstat(g.ret), "win": (g.ret > 0).mean(), "excess": g.excess.mean(),
                               "with_funding": g.ret_fund.mean(), "median": g.ret.median()})
    print("per trade, trading the gap's direction (gap-downs short), 15 sessions, 2.5 ATR stop")
    print(T.groupby(["kind", "bucket", "set"], observed=True).apply(agg, include_groups=False).round(4).to_string())
    print("\nthe live earnings rule's gap-up set (>=10%, or 7-10% above the 60-day), earnings vs news:")
    live = T[(T.side > 0) & ((T.gap >= 0.10) | ((T.gap >= 0.07) & T.up60))]
    print(live.groupby(["kind", "set"]).apply(agg, include_groups=False).round(4).to_string())
