"""R4h: which kind of trend B trade fades? B = exactly one of (volume >= its 20-day average, within 20% of the 90-day
high): "volume" B (a loud breakout from deep below the high) vs "near-high" B (quiet, near the high). Per trade by half and
coin group (live rules: BTC regime, btcweak), then the account (r8e) without each kind. Usage: python research/r4h_trend_b_split.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW, vote  # noqa: E402
from sim import atr, simulate  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r8e_budgets as B  # noqa: E402

BTC = P8.CR["BTC"].Close
BV = vote(BTC)
names = sorted(P8.CR)
P8.PRIO.update({"tBv": 3, "tBh": 3})
P8.SCALE.update({"tBv": 0.5, "tBh": 0.5})


def cands(crypto):
    out = [t for t in P8.candidates(crypto, {}) if t["fam"] != "trendB"]
    rows = []
    for k, f in crypto.items():
        c, a = f.Close, atr(f)
        v = vote(c)
        reg = P8.BTC_UP.reindex(f.index).ffill().fillna(False)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        dd90 = c / c.rolling(90).max() - 1
        loud, high = vr >= 1.0, dd90 > -0.2
        weak = (BV.reindex(f.index).ffill() < 0) & (k != "BTC")
        ent = (v == 1) & (v.shift(1) != 1) & reg & (loud ^ high) & ~weak
        for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), a.to_numpy(), sl=1.5, fee=0.0007, fund=0.10 / 365):
            fam = "tBv" if loud.iloc[t["i"]] else "tBh"
            out.append({**t, "mk": k, "fam": fam, "dist": 1.5 * a.iloc[t["i"]] / c.iloc[t["i"]], "f": f, "entry_day": pd.Timestamp(f.index[t["i"]]).normalize(), "is_us": False})
            rows.append({"t": t["t"], "ret": t["ret"], "fam": fam, "grp": "G1" if names.index(k) % 2 == 0 else "G2"})
    return out, pd.DataFrame(rows)


cs, T = cands(P8.CR)
T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
pd.set_option("display.width", 200)
print("trend B by kind (avg per trade, n):")
print(T.groupby(["fam", "half"]).ret.agg(["size", "mean"]).unstack().round(4).to_string())
print(T.groupby(["fam", "grp"]).ret.mean().unstack().round(4).to_string())
print(T.groupby("fam").ret.agg(["size", "mean", "median", lambda x: (x > 0).mean()]).round(4).to_string())
rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    cs_, _ = cands(crypto)
    for nm, sc in (("現行（兩種 B 都做）", {}), ("不做放量型 B", {"tBv": 0}), ("不做貼高型 B", {"tBh": 0}), ("B 都不做", {"tBv": 0, "tBh": 0})):
        r = B.account(cs_, heat_us=0.0, scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, **sc})
        rows.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
print(pd.DataFrame(rows).round(3).to_string(index=False))
