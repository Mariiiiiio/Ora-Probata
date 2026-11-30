"""R13: when does a Pionex spot grid pay? 20 streamed coins, hourly Yahoo candles (~2 years). A grid starts every 2 days
at 00:00 UTC, centred on the price, range +-m x (daily vol x sqrt(days)), step = s x daily vol, 0.05% fee per fill.
Compared with holding and with cash, and split by the regime at the start (trend vote, efficiency ratio = how straight
the last 14 days were, BTC regime). Usage: python research/r13_grid.py"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from grid import run_grid, spacing_ok  # noqa: E402
from r1_crypto import vote  # noqa: E402

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "crypto_1h.pkl")
DY = pd.read_pickle(D / "crypto.pkl")
btc = DY["BTC"].Close
btc_up = btc > btc.rolling(200).mean()
rows = []
for c, h in H.items():
    d = DY.get(c)
    if d is None:
        continue
    dc = d.Close
    v = vote(dc)
    vol = dc.pct_change().rolling(30).std()
    er = (dc - dc.shift(14)).abs() / dc.diff().abs().rolling(14).sum()  # 1 = a straight line, 0 = pure chop
    starts = h.index[(h.index.hour == 0)][::2]
    o, hi_, lo_, cl = (h[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    pos = {t: i for i, t in enumerate(h.index)}
    for t0 in starts:
        day = (t0 - pd.Timedelta(days=1)).tz_localize(None).normalize()  # the last completed daily bar
        if day not in vol.index or not np.isfinite(vol.get(day, np.nan)):
            continue
        sd, i0 = float(vol[day]), pos[t0]
        for days, m, step in itertools.product((7, 14), (1.0, 1.5, 2.0), (0.3, 0.6)):
            j = i0 + days * 24
            if j > len(cl):
                continue
            p0 = o[i0]
            w = m * sd * np.sqrt(days)
            lo, hi = p0 * (1 - w), p0 * (1 + w)
            n = max(2, int(round(2 * w / (step * sd))))
            if not spacing_ok(lo, hi, n) or lo <= 0:
                continue
            r = run_grid(o[i0:j], hi_[i0:j], lo_[i0:j], cl[i0:j], lo, hi, n)
            rows.append({"coin": c, "t": t0, "days": days, "m": m, "step": step, "n": n, "w": w, "ret": r["ret"], "hold": r["hold"],
                         "cycles": r["cycles"], "out": r["out_lo"] + r["out_hi"], "vote": float(v.get(day, np.nan)), "er": float(er.get(day, np.nan)),
                         "btc_up": bool(btc_up.get(day, False)), "vol": sd})
T = pd.DataFrame(rows)
T.to_pickle(D / "r13.pkl")
pd.set_option("display.width", 230)
print("windows", len(T), "coins", T.coin.nunique(), T.t.min().date(), "..", T.t.max().date())
g = T.groupby(["days", "m", "step"]).agg(n=("ret", "size"), grids=("n", "median"), avg=("ret", "mean"), med=("ret", "median"),
                                         win=("ret", lambda x: (x > 0).mean()), hold=("hold", "mean"),
                                         beat_hold=("ret", lambda x: (x > T.loc[x.index, "hold"]).mean()), p5=("ret", lambda x: x.quantile(0.05)),
                                         out=("out", "mean"))
print(g.round(4).to_string())
print("\nby regime at the start (14 days, m 1.5, step 0.3):")
S = T[(T.days == 14) & (T.m == 1.5) & (T.step == 0.3)].copy()
S["vote_b"] = S.vote.round(2)
S["er_b"] = pd.qcut(S.er, 4, labels=["最震盪", "震盪", "趨勢", "最趨勢"])
for k in ("vote_b", "er_b", "btc_up"):
    print(S.groupby(k, observed=True).agg(n=("ret", "size"), avg=("ret", "mean"), med=("ret", "median"), win=("ret", lambda x: (x > 0).mean()),
                                          hold=("hold", "mean"), p5=("ret", lambda x: x.quantile(0.05))).round(4).to_string())
