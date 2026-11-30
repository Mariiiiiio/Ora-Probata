"""R10b: funding extremes as their own crypto signal. At each UTC close, the coin's average funding over the last 3 days
(Binance, 9 prints, annualized). Crowded shorts (funding very negative) -> long; crowded longs (very positive) -> short.
Held 3 / 5 / 10 days at the close; costs 0.07%/side and the funding actually paid or received while held. 58 coins
2020-2026, halves 2020-22 / 2023-26, and inside BTC's regime. Usage: python research/r10b_funding_signal.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
CR = pd.read_pickle(D / "crypto.pkl")
FR = pd.read_pickle(D / "funding.pkl")
btc = CR["BTC"].Close
up = btc > btc.rolling(200).mean()
rows = []
for c, s in FR.items():
    if c not in CR:
        continue
    f = CR[c][CR[c].index >= "2020-01-01"]
    daily = s.resample("1D", label="right", closed="right").mean()  # prints up to each UTC close
    daily.index = daily.index.tz_localize(None).normalize() - pd.Timedelta(days=1)  # label by the bar it closes
    paid = s.resample("1D", label="right", closed="right").sum()
    paid.index = paid.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
    ann = (daily.rolling(3).mean() * 3 * 365).reindex(f.index)
    paid = paid.reindex(f.index).fillna(0.0)
    cl = f.Close.to_numpy(float)
    reg = up.reindex(f.index).ffill().fillna(False).to_numpy()
    a = ann.to_numpy()
    p = paid.to_numpy()
    for i in range(3, len(cl) - 11):
        if not np.isfinite(a[i]):
            continue
        for side, cond in ((1, a[i] <= -0.20), (-1, a[i] >= 0.60)):
            if not cond or (np.isfinite(a[i - 1]) and ((a[i - 1] <= -0.20) if side > 0 else (a[i - 1] >= 0.60))):
                continue  # the first day of the extreme only
            row = {"coin": c, "t": f.index[i], "side": side, "ann": a[i], "btc_up": bool(reg[i])}
            for H in (3, 5, 10):
                row[f"r{H}"] = side * (cl[i + H] / cl[i] - 1) - 0.0014 - side * p[i + 1:i + H + 1].sum()
            rows.append(row)
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2023-01-01", "2020-22", "2023-26")
pd.set_option("display.width", 200)
for side, g in T.groupby("side"):
    print(f"\n{'long on crowded shorts (funding <= -20%/yr)' if side > 0 else 'short on crowded longs (funding >= +60%/yr)'}: n={len(g)}")
    print(g.groupby("half")[["r3", "r5", "r10"]].agg(["mean", "size"]).round(4).to_string())
    print(g.groupby("btc_up")[["r3", "r5", "r10"]].mean().round(4).to_string())
    for H in (3, 5, 10):
        x = g[f"r{H}"]
        m = g.groupby("t")[f"r{H}"].mean()
        print(f"  {H}d: avg {x.mean():+.4f} win {(x > 0).mean():.2f} t {x.mean() / (x.std(ddof=1) / np.sqrt(len(x))):.2f} | by-date t {m.mean() / (m.std(ddof=1) / np.sqrt(len(m))):.2f}")

# robustness for the long side
L = T[T.side > 0].copy()
print("\nlong side, by depth (annualized 3-day funding):")
print(L.groupby(pd.cut(L.ann, [-99, -1.0, -0.5, -0.2]), observed=True)[["r3", "r5", "r10"]].agg(["mean", "size"]).round(4).to_string())
# price-only part: add back the funding the long received
rows2 = []
for c, s in FR.items():
    if c not in CR:
        continue
    paid = s.resample("1D", label="right", closed="right").sum()
    paid.index = paid.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
    for _, r in L[L.coin == c].iterrows():
        rows2.append(-paid[(paid.index > r.t) & (paid.index <= r.t + pd.Timedelta(days=10))].sum())
L["recv10"] = rows2
print(f"funding received over 10 days: avg {L.recv10.mean():+.4f} (price part {L.r10.mean() - L.recv10.mean():+.4f})")
# overlap with the dip signal (RSI(2) < 5 above the 200-day on the same coin within 2 days)
from r2_us import rsi  # noqa: E402
ov = []
for _, r in L.iterrows():
    f = CR[r.coin]
    c_ = f.Close
    d = ((c_ > c_.rolling(200).mean()) & (rsi(c_, 2) < 5)).reindex(f.index)
    w = d[(d.index >= r.t - pd.Timedelta(days=2)) & (d.index <= r.t)]
    ov.append(bool(w.any()))
L["dip_overlap"] = ov
print("overlap with the dip signal:", round(L.dip_overlap.mean(), 3), "| r10 with / without overlap:", L.groupby("dip_overlap").r10.agg(["size", "mean"]).round(4).to_dict("index"))
L.to_pickle(D / "r10b_long.pkl")
