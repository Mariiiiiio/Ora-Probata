"""R16b: is the earnings-gap volume grade honest? r16 graded by the reaction day's FULL volume but entered at that day's
OPEN, when the volume is unknown (look-ahead). Here: (1) the biased version for reference, (2) entry at the reaction
day's CLOSE (full volume known), hold 15 sessions, 2.5 ATR stop; by volume tercile and halves."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from sim import atr  # noqa: E402
D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl"); Y = pd.read_pickle(D / "us.pkl")
rows = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]; idx = f.index; a = atr(f)
    for ts in e.index:
        local = ts.tz_convert("America/New_York"); day = pd.Timestamp(local.date()); later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 17 >= len(idx):
            continue
        o = float(f.Open.iloc[k]); gap = o / f.Close.iloc[k - 1] - 1
        upt = f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()
        if not ((gap >= 0.07 and upt) or gap >= 0.10):
            continue
        vr = f.Volume.iloc[k] / f.Volume.iloc[k - 50:k].mean()
        for mode in ("open", "close"):
            px0 = o if mode == "open" else float(f.Close.iloc[k])
            first = k if mode == "open" else k + 1
            sl, px = px0 - 2.5 * float(a.iloc[k - 1]), float(f.Close.iloc[first + 14])
            for j in range(first, first + 15):
                if (j > k or mode == "close") and f.Open.iloc[j] <= sl and j != k:
                    px = float(f.Open.iloc[j]); break
                if f.Low.iloc[j] <= sl and not (mode == "close" and j == k):
                    px = sl; break
            rows.append({"mode": mode, "vr": vr, "ret": px / px0 - 1 - 0.0016, "day": fd, "d0": float(f.Close.iloc[k]) / o - 1})
T = pd.DataFrame(rows)
T["vq"] = T.groupby("mode").vr.transform(lambda x: pd.qcut(x, 3, labels=["量低", "量中", "量高"]))
mid = T.day.sort_values().iloc[len(T) // 2]
pd.set_option("display.width", 200)
for mode, g in T.groupby("mode"):
    print(f"\nentry at the reaction day's {mode}:")
    s = g.groupby("vq", observed=True).agg(n=("ret", "size"), avg=("ret", "mean"), med=("ret", "median"), win=("ret", lambda x: (x > 0).mean()), day0=("d0", "mean"))
    h = g.groupby(["vq", g.day >= mid], observed=True).ret.mean().unstack().rename(columns={False: "前半", True: "後半"})
    print(pd.concat([s, h], axis=1).round(4).to_string())
    print("  all:", round(g.ret.mean(), 4), "n", len(g))
