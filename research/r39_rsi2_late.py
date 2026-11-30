"""R39: how late can a US RSI(2) dip still be bought? Plans fire after the 16:00 New York close and, after FRESH_H = 3
hours, a signal only goes to the shadow book (a computer asleep or restarting at the close misses them). Every
graded dip (live rule: plans.us_history) on the Pionex stock perps with hourly perp candles (23 perps since 2025-09,
88 more since 2026-04), bought on the perp k hours after the close (k = 0..18; 17 = 09:00 the next morning, 18 = after
the open), same exit (the first close above the prior day's high), 0.16% costs. Usage: python research/r39_rsi2_late.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402

D = Path(__file__).parent / "data"
ET = "America/New_York"
LAGS = (0, 1, 3, 6, 9, 12, 15, 17, 18)


if __name__ == "__main__":
    H = {**pd.read_pickle(D / "pionex_60M_more.pkl"), **pd.read_pickle(D / "pionex_60M.pkl")}
    Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us_pionex_long.pkl"), **pd.read_pickle(D / "us.pkl")}
    spy = Y["SPY"].Close
    rows = []
    for s, h in H.items():
        tk = s[:-11]
        if not s.endswith("X_USDT_PERP") or tk not in Y:
            continue
        f = Y[tk]
        g = pd.DataFrame({"o": f.Open, "h": f.High, "l": f.Low, "c": f.Close})
        hc = h.Close.copy()
        hc.index = hc.index.tz_convert(ET) if hc.index.tz is not None else hc.index.tz_localize("UTC").tz_convert(ET)
        for t in plans.us_history(g, spy)["trades"]:
            if t.get("ret") is None:
                continue
            day = pd.Timestamp(t["t0"], unit="ms")
            close_t = pd.Timestamp(day.date()).tz_localize(ET) + pd.Timedelta(hours=16)
            if close_t < hc.index[0] + pd.Timedelta(days=1):
                continue
            row = {"sym": tk, "t": day, "base": t["ret"]}
            for k in LAGS:
                # the hourly candle starting at close + k hours, its open: the perp's price at that moment
                w = hc[hc.index >= close_t + pd.Timedelta(hours=k)]
                if not len(w) or (w.index[0] - (close_t + pd.Timedelta(hours=k))) > pd.Timedelta(hours=2):
                    row[f"h{k}"] = np.nan
                    continue
                px = float(h.Open.loc[h.index[h.index.get_indexer([w.index[0].tz_convert("UTC")])[0]]]) if False else float(w.iloc[0])
                row[f"h{k}"] = t["p1"] / px - 1 - plans.COST["rsi2"]
            row["perp0_vs_close"] = (float(hc[hc.index >= close_t].iloc[0]) / t["p0"] - 1) if len(hc[hc.index >= close_t]) else np.nan
            rows.append(row)
    T = pd.DataFrame(rows).dropna(subset=["h0"])
    pd.set_option("display.width", 200)
    print(f"graded RSI(2) dips with hourly perp prices: {len(T)} signals on {T.sym.nunique()} perps, {T.t.min().date()} to {T.t.max().date()}")
    print(f"the perp an hour after the close vs the official close: median {T.perp0_vs_close.median():+.4f}")
    cols = ["base"] + [f"h{k}" for k in LAGS]
    out = pd.DataFrame({c: {"avg": T[c].mean(), "median": T[c].median(), "win": (T[c] > 0).mean(), "n": T[c].notna().sum()} for c in cols})
    print("per trade by hours after the 16:00 close (base = the official close, as researched)")
    print(out.round(4).to_string())
    m = T.groupby(T.t.dt.to_period("M"))[cols].mean()
    print("\nmonth-clustered t:", {c: round(float(m[c].mean() / (m[c].std(ddof=1) / np.sqrt(m[c].notna().sum()))), 2) for c in cols})
    T["half"] = np.where(T.t < T.t.median(), "1st half", "2nd half")
    print("\nby half:")
    print(T.groupby("half")[cols].mean().round(4).to_string())
