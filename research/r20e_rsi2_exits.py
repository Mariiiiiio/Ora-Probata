"""R20e: exits for the graded US RSI(2) dip (2-3 points, no news): first close above the 5-day average (live), RSI(2)
above 70, a close above the prior day's high, the 10-day average, or a fixed 3 / 5 sessions. Design set 2005-2026 by
half, out of sample 1995-2004 and the Pionex-only names (2011-2026). Usage: python research/r20e_rsi2_exits.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402

D = Path(__file__).parent / "data"
EXITS = ("ma5", "rsi70", "prior_high", "ma10", "d3", "d5")


def run(data: dict, start: str, label: str) -> list:
    spy = data["SPY"].Close
    spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    out = []
    for t, f in data.items():
        if t == "SPY":
            continue
        c, a = f.Close, atr(f)
        h = f.High.to_numpy(float)
        cl = c.to_numpy(float)
        r2 = rsi(c, 2)
        cond = (c > c.rolling(200).mean()) & (r2 < 5) & spy_up.reindex(c.index).ffill().fillna(False)
        score = ((spy_r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
                 + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
        news = (c - c.shift(1)) / a.shift(1) < -2.5
        ent = np.flatnonzero((first(cond) & (score >= 2) & ~news).to_numpy())
        sig = {"ma5": (c > c.rolling(5).mean()).to_numpy(), "rsi70": (r2 > 70).to_numpy(), "ma10": (c > c.rolling(10).mean()).to_numpy(),
               "prior_high": np.r_[False, cl[1:] > h[:-1]]}
        n, nxt = len(cl), 0
        for i in ent:
            if i < nxt or i >= n - 11 or f.index[i] < pd.Timestamp(start):
                continue
            row = {"set": label, "t": f.index[i]}
            last = i
            for ex in EXITS:
                if ex in ("d3", "d5"):
                    j = i + int(ex[1])
                else:
                    j = next((k for k in range(i + 1, min(n, i + 21)) if sig[ex][k]), min(n - 1, i + 20))
                row[ex] = cl[j] / cl[i] - 1 - 2 * FEE - FUND * (j - i)
                row[f"h_{ex}"] = j - i
                last = max(last, j)
            nxt = i + row["h_ma5"] + 1  # one position at a time, as the live plan (its own exit)
            out.append(row)
    return out


rows = run(G.new, "2005-01-01", "design")
rows += run(pd.read_pickle(D / "us_old.pkl"), "1995-01-01", "OOS 1995-04")
L = pd.read_pickle(D / "us_pionex_long.pkl")
rows += run({**L, "SPY": pd.read_pickle(D / "us.pkl")["SPY"]}, "2011-01-01", "Pionex-only")
T = pd.DataFrame(rows)
T.loc[T.set == "design", "set"] = np.where(T[T.set == "design"].t < "2016-01-01", "design 2005-15", "design 2016-26")
pd.set_option("display.width", 220)
print("average net return per trade (and per day held) by exit")
avg = T.groupby("set")[list(EXITS)].mean()
per_day = pd.DataFrame({ex: T.groupby("set")[ex].sum() / T.groupby("set")[f"h_{ex}"].sum() for ex in EXITS})
print(avg.round(4).to_string())
print("\nper day held:")
print(per_day.round(5).to_string())
print("\nn:", T.groupby("set").size().to_dict(), "| median hold:", {ex: float(T[f"h_{ex}"].median()) for ex in EXITS})
