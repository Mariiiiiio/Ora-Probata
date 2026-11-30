"""R8h: the US budget on its own: earnings gaps (A: volume >= 5x, B: the rest), RSI(2) dips, or both; 100 US names,
2013-2026 (earnings dates start 2013), 1% risk per trade, US heat 2% / 4%. Earnings trades enter at the reaction day's
open; approximated in the daily book as starting the day before (the realized return is exact, the timing one day off)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r8e_budgets as B  # noqa: E402
from sim import atr  # noqa: E402
D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
US = {k: v for k, v in P8.US.items() if k in E}
P8.SCALE.update({"peadA": 1.0, "peadB": 0.5}); P8.PRIO.update({"peadA": 0, "peadB": 3})
cands = [t for t in P8.candidates({}, US)]
for t, e in E.items():
    f = US.get(t)
    if f is None:
        continue
    idx, a = f.index, atr(f)
    for ts in e.index:
        local = ts.tz_convert("America/New_York"); day = pd.Timestamp(local.date()); later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None:
            continue
        k = idx.get_loc(fd)
        if k < 60 or k + 16 >= len(idx):
            continue
        o = float(f.Open.iloc[k]); gap = o / f.Close.iloc[k - 1] - 1
        if not ((gap >= 0.07 and f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()) or gap >= 0.10):
            continue
        vr = f.Volume.iloc[k] / f.Volume.iloc[k - 50:k].mean()
        sl, j, px = o - 2.5 * float(a.iloc[k - 1]), k + 14, float(f.Close.iloc[k + 14])
        for m in range(k, k + 15):
            if m > k and f.Open.iloc[m] <= sl: px, j = float(f.Open.iloc[m]), m; break
            if f.Low.iloc[m] <= sl: px, j = sl, m; break
        cands.append({"i": k - 1, "j": j, "side": 1, "ret": px / o - 1 - 0.0016, "mk": t, "fam": "peadA" if vr >= 5 else "peadB",
                      "dist": 2.5 * float(a.iloc[k - 1]) / o, "f": f, "entry_day": pd.Timestamp(idx[k - 1]).normalize(), "is_us": True})
rows = []
for nm, sc, heat in (("只做財報跳空", {"rsi2": 0, "rsi2C": 0}, 2.0), ("只做超賣反彈", {"peadA": 0, "peadB": 0}, 2.0), ("兩者（2%）", {}, 2.0),
                     ("兩者（4%）", {}, 4.0), ("財報跳空（4%）", {"rsi2": 0, "rsi2C": 0}, 4.0)):
    r = B.account(cands, heat_cr=0.0, heat_us=heat, scale={"trendA": 0, "trendB": 0, "trendC": 0, "cdip": 0, **sc}, start="2013-06-01")
    rows.append({"variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
