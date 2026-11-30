"""R40: earnings gaps found late (the server down at the open): the plan is only sent 09:31-11:00 New York. Entry at the
open (live rule) vs at the reaction day's close, same exit day (the 15th session from the gap), 2.5 ATR stop measured
from each entry, 0.16% costs. Design set by half and the Pionex-only names, month-clustered.
Usage: python research/r40_pead_late.py"""
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402

D = Path(__file__).parent / "data"
ET = plans.ET


def gaps(data: dict, E: dict, start: str, label: str) -> list:
    rows = []
    for tk, e in E.items():
        f = data.get(tk)
        if f is None:
            continue
        f = f[f.index >= start]
        if len(f) < 100:
            continue
        o, h, l, c = (f[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        a = plans._atr_series(f).to_numpy()
        rep = sorted(ts.tz_convert(ET) for ts in e.index)
        for k in range(61, len(c) - 15):
            pc = datetime.combine(f.index[k - 1].date(), datetime.min.time()).replace(hour=16, tzinfo=ET)
            op = datetime.combine(f.index[k].date(), datetime.min.time()).replace(hour=9, minute=30, tzinfo=ET)
            if not any(pc <= r <= op for r in rep):
                continue
            g = o[k] / c[k - 1] - 1
            if not (g >= 0.10 or (g >= 0.07 and c[k - 1] > c[k - 60:k].mean())) or not a[k - 1] == a[k - 1]:
                continue
            out = {"set": label, "t": f.index[k], "sym": tk, "gap": g}
            for nm, px0, first in (("open", o[k], k), ("close", c[k], k + 1)):
                stop, px = px0 - 2.5 * a[k - 1], c[k + 14]
                if nm == "close" and l[k] <= o[k] - 2.5 * a[k - 1]:
                    pass  # the open entry may have stopped on day k; the close entry starts fresh from the close
                for m in range(first, k + 15):
                    if m > first - (nm == "open") and o[m] <= stop and m > k:
                        px = o[m]
                        break
                    if l[m] <= stop and (m > k or nm == "open"):
                        px = stop
                        break
                out[nm] = px / px0 - 1 - plans.COST["pead"]
            out["day_move"] = c[k] / o[k] - 1
            rows.append(out)
    return rows


if __name__ == "__main__":
    T = pd.DataFrame(gaps(pd.read_pickle(D / "us.pkl"), pd.read_pickle(D / "earnings.pkl"), "2013-06-01", "design")
                     + gaps(pd.read_pickle(D / "us_pionex_long.pkl"), pd.read_pickle(D / "earnings_pionex.pkl"), "2013-06-01", "Pionex-only"))
    T.loc[T.set == "design", "set"] = np.where(T[T.set == "design"].t < "2020-01-01", "design 2013-19", "design 2020-26")
    tc = lambda s: s.mean() / (s.std(ddof=1) / np.sqrt(len(s))) if len(s) > 2 else float("nan")
    out = []
    for s_, g in T.groupby("set"):
        m = g.groupby(g.t.dt.to_period("M"))[["open", "close"]].mean()
        out.append({"set": s_, "n": len(g), "open": g.open.mean(), "close": g.close.mean(), "diff": (g.close - g.open).mean(),
                    "t_diff_month": tc((m.close - m.open)), "gap_day_move": g.day_move.mean(), "t_close_month": tc(m.close)})
    pd.set_option("display.width", 200)
    print("earnings gaps (live rule): entry at the open vs the reaction day's close, out on the same day")
    print(pd.DataFrame(out).round(4).to_string(index=False))
