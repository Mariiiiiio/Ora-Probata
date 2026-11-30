"""R21e: shorting earnings gap-downs (the mirror of the gap-up plan: gap <= -10%, or <= -7% while below the 60-day
average; short at the reaction day's open, 15 sessions, 2.5 ATR stop above), on the 100-name design set and the
Pionex-only names, by half. Costs 0.16% + funding paid to shorts at 0 (conservative). Usage: python research/r21e_pead_short.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
SETS = {"design (100 large caps)": (pd.read_pickle(D / "earnings.pkl"), pd.read_pickle(D / "us.pkl")),
        "Pionex-only (small/mid)": (pd.read_pickle(D / "earnings_pionex.pkl"), pd.read_pickle(D / "us_pionex_long.pkl"))}


def atr(f, n=14):
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


for label, (E, Y) in SETS.items():
    rows = []
    for t, e in E.items():
        f = Y.get(t)
        if f is None or t in ("SPY", "QQQ"):
            continue
        idx, a = f.index, atr(f)
        lo, hi, cl, op = f.Low.to_numpy(), f.High.to_numpy(), f.Close.to_numpy(), f.Open.to_numpy()
        for ts in e.index:
            local = ts.tz_convert("America/New_York")
            day = pd.Timestamp(local.date())
            later = idx[idx > day]
            fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
            if fd is None:
                continue
            k = idx.get_loc(fd)
            if k < 60 or k + 16 >= len(idx):
                continue
            o, gap = op[k], op[k] / cl[k - 1] - 1
            down = cl[k - 1] < cl[k - 60:k].mean()
            if not ((gap <= -0.07 and down) or gap <= -0.10):
                continue
            for H in (5, 15):
                sl, px = o + 2.5 * float(a.iloc[k - 1]), cl[k + H - 1]
                for j in range(k, k + H):
                    if j > k and op[j] >= sl:
                        px = op[j]; break
                    if hi[j] >= sl:
                        px = sl; break
                rows.append({"t": t, "day": fd, "H": H, "gap": gap, "ret": -(px / o - 1) - 0.0016})
    T = pd.DataFrame(rows).drop_duplicates(["t", "day", "H"])
    if T.empty:
        continue
    half = T.day.sort_values().iloc[len(T) // 2]
    print(f"\n{label}:")
    for H, g in T.groupby("H"):
        print(f"  hold {H}: n={len(g)} avg={g.ret.mean():+.4f} med={g.ret.median():+.4f} win={(g.ret > 0).mean():.2f} "
              f"t={g.ret.mean() / (g.ret.std(ddof=1) / np.sqrt(len(g))):.2f} | halves {g[g.day < half].ret.mean():+.4f} / {g[g.day >= half].ret.mean():+.4f}")
