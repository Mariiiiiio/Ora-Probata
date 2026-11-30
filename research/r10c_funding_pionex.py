"""R10c: the crowded-short long (r10b) with Pionex's own funding prints (research/funding_crypto.py, the 40 plan coins
since 2023; intervals 4h or 8h): 3-day average funding annualized between -100% and -20% -> long at the UTC close, held
10 days (also 5). Prices from the research daily data. Usage: python research/r10c_funding_pionex.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
CR = pd.read_pickle(D / "crypto.pkl")
PF = pd.read_pickle(D / "funding_pionex_crypto.pkl")
BF = pd.read_pickle(D / "funding.pkl")
rows = []
for src, FR in (("Pionex", PF), ("Binance", BF)):
    for c, s in FR.items():
        if c not in CR or len(s) < 30:
            continue
        s = s[s.index >= pd.Timestamp("2023-03-01", tz="UTC")]
        ivl = float(pd.Series(s.index).diff().dt.total_seconds().median()) / 3600
        f = CR[c][CR[c].index >= "2023-03-01"]
        per_day = s.resample("1D", label="right", closed="right").mean()
        per_day.index = per_day.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
        paid = s.resample("1D", label="right", closed="right").sum()
        paid.index = paid.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
        ann = (per_day.rolling(3).mean() * 8760 / ivl).reindex(f.index).to_numpy()
        p = paid.reindex(f.index).fillna(0.0).to_numpy()
        cl = f.Close.to_numpy(float)
        inside = lambda x: np.isfinite(x) and -1.0 < x <= -0.2
        for i in range(3, len(cl) - 11):
            if inside(ann[i]) and not inside(ann[i - 1]):
                rows.append({"src": src, "coin": c, "t": f.index[i], "ann": ann[i],
                             "r5": cl[i + 5] / cl[i] - 1 - 0.0014 - p[i + 1:i + 6].sum(), "r10": cl[i + 10] / cl[i] - 1 - 0.0014 - p[i + 1:i + 11].sum()})
T = pd.DataFrame(rows)
for src, g in T.groupby("src"):
    m = g.groupby("t").r10.mean()
    print(f"{src} funding (2023-03..): n={len(g)} coins={g.coin.nunique()} r5 {g.r5.mean():+.4f} r10 {g.r10.mean():+.4f} win {(g.r10 > 0).mean():.2f} "
          f"t {g.r10.mean() / (g.r10.std(ddof=1) / np.sqrt(len(g))):.2f} by-date t {m.mean() / (m.std(ddof=1) / np.sqrt(len(m))):.2f}")
    print("   by year:", g.groupby(g.t.dt.year).r10.agg(["size", "mean"]).round(4).to_dict("index"))
