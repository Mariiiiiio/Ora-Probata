"""R4: can an entry filter or a smarter exit improve the crypto trend plan (vote turns +1 with BTC above its 200-day,
exit on the first close below an average, 1.5 ATR stop)? Each idea has an economic reason; halves guard against luck.
Usage: python research/r4_filters.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE, FUND, vote  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

data = pd.read_pickle(Path(__file__).parent / "data" / "crypto.pkl")
data = {k: f[f.index >= "2016-06-01"] for k, f in data.items() if len(f[f.index >= "2016-06-01"]) >= 300}
btc = data["BTC"].Close
btc_up = btc > btc.rolling(200).mean()
btc_r30 = btc.pct_change(30)
V = {k: vote(f.Close) for k, f in data.items()}
breadth = (pd.DataFrame({k: (v == 1).astype(float).where(v.notna()) for k, v in V.items()}).mean(axis=1))
breadth_dn = (pd.DataFrame({k: (v == -1).astype(float).where(v.notna()) for k, v in V.items()}).mean(axis=1))

FEAT = {}
for k, f in data.items():
    c = f.Close
    a = atr(f)
    FEAT[k] = pd.DataFrame({
        "vr": f.Volume / f.Volume.rolling(20).mean().shift(1),
        "rs30": c.pct_change(30) - btc_r30.reindex(c.index),
        "ext": (c - c.rolling(20).mean()) / a,
        "vol30": c.pct_change().rolling(30).std() * np.sqrt(365),
        "breadth": breadth.reindex(c.index), "breadth_dn": breadth_dn.reindex(c.index),
        "r7": c.pct_change(7), "dd90": c / c.rolling(90).max() - 1,
    })
vol_med = pd.concat([x.vol30 for x in FEAT.values()], axis=1).median(axis=1)

LONG = {
    "基準": lambda x: True,
    "廣度≥30%": lambda x: x.breadth >= 0.3, "廣度≥50%": lambda x: x.breadth >= 0.5, "廣度<30%": lambda x: x.breadth < 0.3,
    "量≥1.0": lambda x: x.vr >= 1.0, "量≥1.5": lambda x: x.vr >= 1.5, "量<1.0": lambda x: x.vr < 1.0,
    "強於BTC": lambda x: x.rs30 > 0, "弱於BTC": lambda x: x.rs30 <= 0,
    "乖離≤2ATR": lambda x: x.ext <= 2, "乖離>2ATR": lambda x: x.ext > 2,
    "低波動": lambda x: x.vol30 <= vol_med.reindex(x.index), "高波動": lambda x: x.vol30 > vol_med.reindex(x.index),
    "7日漲>15%": lambda x: x.r7 > 0.15, "7日漲≤15%": lambda x: x.r7 <= 0.15,
    "離高點<20%": lambda x: x.dd90 > -0.2, "離高點≥20%": lambda x: x.dd90 <= -0.2,
}


def run(side, filt, exit_kind="X2", sl=1.5, trail=None, max_hold=None):
    ts_all, pnl = [], []
    for k, f in data.items():
        v, a, x = V[k], atr(f).to_numpy(), FEAT[k]
        reg = btc_up.reindex(f.index).ffill().fillna(False)
        ent = (v == side) & (v.shift(1) != side) & (reg if side > 0 else ~reg)
        ent &= pd.Series(filt(x), index=f.index).fillna(False).astype(bool) if callable(filt) else True
        if exit_kind == "X2":
            ex = (v < 1) if side > 0 else (v > -1)
        elif exit_kind == "X2|10":  # out at the first close under the 10-day once up 3 ATR (lock in a fast run)
            ex = (v < 1) if side > 0 else (v > -1)
        ts = simulate(f, ent.to_numpy(), side, ex.to_numpy(), a, sl=sl, trail=trail, max_hold=max_hold, fee=FEE, fund=FUND)
        for t in ts:
            t["coin"] = k
        ts_all += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    return ts_all, P


def row(name, ts, P):
    s = stats(ts)
    return {"filter": name, "n": s.get("n", 0), "win": s.get("win"), "avg": s.get("avg"), "pf": s.get("pf"), **curve_stats(P),
            "sh1": curve_stats(P[P.index < "2022-01-01"])["sharpe"], "sh2": curve_stats(P[P.index >= "2022-01-01"])["sharpe"]}


pd.set_option("display.width", 220)
rows = [row(n, *run(1, f)) for n, f in LONG.items()]
print("LONG entries (BTC above its 200-day), exit X2, stop 1.5 ATR")
print(pd.DataFrame(rows).round(3).to_string(index=False))

SHORT = {"基準": lambda x: True, "空方廣度≥30%": lambda x: x.breadth_dn >= 0.3, "空方廣度≥50%": lambda x: x.breadth_dn >= 0.5,
         "弱於BTC": lambda x: x.rs30 <= 0, "強於BTC": lambda x: x.rs30 > 0, "量≥1.5": lambda x: x.vr >= 1.5,
         "乖離≥-2ATR": lambda x: x.ext >= -2, "乖離<-2ATR": lambda x: x.ext < -2, "高波動": lambda x: x.vol30 > vol_med.reindex(x.index)}
rows = [row(n, *run(-1, f)) for n, f in SHORT.items()]
print("\nSHORT entries (BTC below its 200-day), exit X2, stop 1.5 ATR")
print(pd.DataFrame(rows).round(3).to_string(index=False))

print("\nLONG exits: trailing stops and time stops on top of the close rule")
rows = []
for nm, kw in (("基準", {}), ("移動停損 3ATR", {"trail": 3.0}), ("移動停損 5ATR", {"trail": 5.0}), ("最多 20 天", {"max_hold": 20}),
               ("最多 40 天", {"max_hold": 40}), ("停損 1.0ATR", {"sl": 1.0}), ("停損 2.5ATR", {"sl": 2.5})):
    rows.append(row(nm, *run(1, LONG["基準"], **kw)))
print(pd.DataFrame(rows).round(3).to_string(index=False))
