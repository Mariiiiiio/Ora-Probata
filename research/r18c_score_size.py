"""R18c: size crypto dips by their exact score? Account (r8e: crypto heat 6%, 1% risk, best first) with trend A/B and
dips by score: 1 point at half risk, 2 at full, 3 at full / 1.5x / 2x. Both universes, halves.
Usage: python research/r18c_score_size.py"""
import contextlib
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r8e_budgets as B  # noqa: E402

btc = P8.CR["BTC"].Close
br2 = rsi(btc, 2)
P8.PRIO.update({"cdip3": 1, "cdip2": 2, "cdip1": 4})


def cands(crypto):
    out = [t for t in P8.candidates(crypto, {}) if t["fam"] != "cdip"]
    for k, f in crypto.items():
        c, a = f.Close, atr(f)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (br2.reindex(f.index).ffill() < 10).astype(int)
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & P8.BTC_UP.reindex(f.index).ffill().fillna(False)
        for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), a.to_numpy(), max_hold=10, fee=0.0007, fund=0.10 / 365):
            s = int(sc.iloc[t["i"]])
            if s >= 1:
                out.append({**t, "mk": k, "fam": f"cdip{s}", "dist": 3 * a.iloc[t["i"]] / c.iloc[t["i"]], "f": f,
                            "entry_day": pd.Timestamp(f.index[t["i"]]).normalize(), "is_us": False})
    return out


rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    cs = cands(crypto)
    for nm, s3 in (("3 分全倉（現行）", 1.0), ("3 分 1.5 倍", 1.5), ("3 分 2 倍", 2.0)):
        r = B.account(cs, heat_us=0.0, scale={"trendC": 0, "rsi2": 0, "rsi2C": 0, "cdip": 0, "cdip1": 0.5, "cdip2": 1.0, "cdip3": s3})
        rows.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
