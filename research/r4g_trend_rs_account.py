"""R4g: a third trend-long point, "weaker than BTC over 30 days" (rs30 < 0), in the account (r8e: crypto heat 6%, 1% risk,
best first, + dips). Variants: current A/B; a 3-point score (A = 2-3, B = 1, none = 0); the current grades but strong
coins (rs30 > 0) one grade lower. Also per-trade by score and half, in return and R. Both universes.
Usage: python research/r4g_trend_rs_account.py"""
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
P8.PRIO.update({"tA": 0, "tB": 3})
P8.SCALE.update({"tA": 1.0, "tB": 0.5})


def cands(crypto, mode):
    out = [t for t in P8.candidates(crypto, {}) if t["fam"] not in ("trendA", "trendB")]
    for k, f in crypto.items():
        c, a = f.Close, atr(f)
        v = vote(c)
        reg = P8.BTC_UP.reindex(f.index).ffill().fillna(False)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        dd90 = c / c.rolling(90).max() - 1
        rs30 = c.pct_change(30) - BTC.pct_change(30).reindex(f.index)
        for t in simulate(f, ((v == 1) & (v.shift(1) != 1) & reg).to_numpy(), 1, (v < 1).to_numpy(), a.to_numpy(), sl=1.5, fee=0.0007, fund=0.10 / 365):
            i = t["i"]
            n2 = int(vr.iloc[i] >= 1.0) + int(dd90.iloc[i] > -0.2)
            weak = bool(rs30.iloc[i] < 0) if k != "BTC" else False
            if mode == "current":
                g = {2: "tA", 1: "tB"}.get(n2)
            elif mode == "score3":
                g = {3: "tA", 2: "tA", 1: "tB"}.get(n2 + int(weak))
            else:  # strong coins one grade lower
                g = {2: "tA", 1: "tB"}.get(n2 - int(not weak and k != "BTC"))
            if g:
                out.append({**t, "mk": k, "fam": g, "dist": 1.5 * a.iloc[i] / c.iloc[i], "f": f, "entry_day": pd.Timestamp(f.index[i]).normalize(),
                            "is_us": False, "n2": n2, "weak": weak})
    return out


rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    for nm, mode in (("現行 A/B", "current"), ("加第三條件（3 分制）", "score3"), ("強於 BTC 降一級", "demote")):
        cs = cands(crypto, mode)
        r = B.account(cs, heat_us=0.0, scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, "trendA": 0, "trendB": 0})
        rows.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
        if mode == "score3":
            T = pd.DataFrame([{"t": x["t"], "ret": x["ret"], "R": x["r"], "s": x["n2"] + int(x["weak"])} for x in cs if x["fam"] in ("tA", "tB")])
            T["half"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
            print(label, "trend longs by 3-point score:\n", T.groupby(["s", "half"]).agg(n=("ret", "size"), ret=("ret", "mean"), R=("R", "mean")).unstack().round(3).to_string())
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))

# priority only: same grades, but within a grade the coins weaker than BTC take the budget first
P8.PRIO.update({"tAw": 0, "tA": 0.5, "tBw": 3, "tB": 3.5})
P8.SCALE.update({"tAw": 1.0, "tBw": 0.5})
rows2 = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    cs = cands(crypto, "current")
    for x in cs:
        if x["fam"] in ("tA", "tB") and x["weak"]:
            x["fam"] += "w"
    r = B.account(cs, heat_us=0.0, scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, "trendA": 0, "trendB": 0})
    rows2.append({"universe": label, "variant": "同級中弱於 BTC 優先", **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
print(pd.DataFrame(rows2).round(3).to_string(index=False))
