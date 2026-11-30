"""R21c: the earnings-gap plan is found after 09:31 New York and bought at the perp's live price. In the Pionex era:
the perp at 10:00 / 10:30 / 11:00 vs the official open (what the research bought), and the 15-session trade from each.
Usage: python research/r21c_pead_entry_time.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
NY = "America/New_York"
H = {**pd.read_pickle(D / "pionex_60M.pkl"), **pd.read_pickle(D / "pionex_60M_more.pkl")}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us_pionex_long.pkl"), **pd.read_pickle(D / "us.pkl")}
E = {**pd.read_pickle(D / "earnings.pkl"), **pd.read_pickle(D / "earnings_pionex.pkl")}
rows, seen = [], set()
for t, e in E.items():
    s, f = f"{t}X_USDT_PERP", Y.get(t)
    if s not in H or f is None:
        continue
    h = H[s].copy(); h.index = h.index.tz_convert(NY)
    idx = f.index
    for ts in e.index:
        local = ts.tz_convert(NY)
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None or (t, fd) in seen or fd < h.index[0].tz_localize(None):
            continue
        seen.add((t, fd))
        k = idx.get_loc(fd)
        if k < 60 or k + 15 >= len(idx):
            continue
        o, c0 = float(f.Open.iloc[k]), float(f.Close.iloc[k - 1])
        gap = o / c0 - 1
        if not ((gap >= 0.07 and c0 > f.Close.iloc[k - 60:k].mean()) or gap >= 0.10):
            continue
        out = float(f.Close.iloc[k + 14])
        row = {"t": t, "day": fd, "gap": gap, "from_open": out / o - 1}
        for hh, mm in ((10, 0), (10, 30), (11, 0)):
            at = pd.Timestamp(fd).tz_localize(NY) + pd.Timedelta(hours=hh, minutes=mm)
            bar = h[h.index + pd.Timedelta(hours=1) <= at]
            px = float(bar.Close.iloc[-1]) if len(bar) and bar.index[-1] >= at - pd.Timedelta(hours=2) else np.nan
            row[f"at_{hh}{mm:02d}"] = px / o - 1
            row[f"from_{hh}{mm:02d}"] = out / px - 1
        rows.append(row)
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print("earnings gaps in the Pionex era:", len(T), "names", T.t.nunique())
print(T[[c for c in T.columns if c.startswith(("at_", "from_"))]].agg(["mean", "median"]).round(4).to_string())
