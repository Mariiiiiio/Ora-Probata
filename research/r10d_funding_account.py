"""R10d: the crowded-short long (r10b: first close with 3-day funding between -100% and -20% a year, held 10 days, sized on
a 3 ATR disaster line, insurance stop 5 ATR) as a third crypto family in the account (r8e: crypto heat 6%, 1% risk,
trend A/B + dips), at half or full risk, from 2020 (funding data). Both universes, halves.
Usage: python research/r10d_funding_account.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402
from sim import atr, simulate  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r8e_budgets as B  # noqa: E402

D = Path(__file__).parent / "data"
FR = pd.read_pickle(D / "funding.pkl")
P8.PRIO.update({"fund": 4})
P8.SCALE.update({"fund": 0.5})


def fund_cands(crypto):
    out = []
    for c, s in FR.items():
        if c not in crypto:
            continue
        f = crypto[c]
        per_day = s.resample("1D", label="right", closed="right").mean()
        per_day.index = per_day.index.tz_localize(None).normalize() - pd.Timedelta(days=1)
        ann = (per_day.rolling(3).mean() * 3 * 365).reindex(f.index)
        inside = (ann > -1.0) & (ann <= -0.2)
        ent = inside & ~inside.shift(1, fill_value=False)
        a = atr(f)
        never = np.zeros(len(f), dtype=bool)
        for t in simulate(f, ent.to_numpy(), 1, never, a.to_numpy(), sl=5.0, max_hold=10, fee=0.0007, fund=0.0):
            out.append({**t, "mk": c, "fam": "fund", "dist": 3 * a.iloc[t["i"]] / f.Close.iloc[t["i"]], "f": f,
                        "entry_day": pd.Timestamp(f.index[t["i"]]).normalize(), "is_us": False})
    return out


rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    base = P8.candidates(crypto, {})
    extra = fund_cands(crypto)
    for nm, cs, sc in (("現行（趨勢 + 超跌）", base, {}), ("+ 空單擁擠反彈 半倉", base + extra, {"fund": 0.5}),
                       ("+ 空單擁擠反彈 全倉", base + extra, {"fund": 1.0})):
        r = B.account(cs, heat_us=0.0, start="2020-06-01", scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, **sc})
        rows.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
    print(label, "funding trades:", len(extra), "avg", round(float(np.mean([x["ret"] for x in extra])), 4))
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))

# its own small budget instead (marked as the "US" class so it never takes the crypto heat)
rows3 = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    base = P8.candidates(crypto, {})
    extra = [{**x, "is_us": True} for x in fund_cands(crypto)]
    for nm, heat in (("獨立額度 1%", 1.0), ("獨立額度 2%", 2.0)):
        r = B.account(base + extra, heat_us=heat, start="2020-06-01", scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, "fund": 0.5})
        rows3.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
print(pd.DataFrame(rows3).round(3).to_string(index=False))
