"""R4e: the account (r8e: crypto heat 6%, 1% risk, best first, trend A/B + dips) with marginal trend breakouts (signal
close no more than 0.1 ATR over the highest average, r4d) skipped or halved. Both universes, halves.
Usage: python research/r4e_margin_account.py"""
import contextlib
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402
from sim import atr  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r8e_budgets as B  # noqa: E402

P8.PRIO.update({"trendAm": 3, "trendBm": 5})
P8.SCALE.update({"trendAm": 1.0, "trendBm": 0.5})


def cands(crypto):
    out = P8.candidates(crypto, {})
    tops = {k: (pd.concat([f.Close.rolling(n).mean() for n in (20, 50, 100)], axis=1).max(axis=1), atr(f)) for k, f in crypto.items()}
    for t in out:
        if t["fam"] in ("trendA", "trendB"):
            top, a = tops[t["mk"]]
            i = t["i"]
            if (t["f"].Close.iloc[i] - top.iloc[i]) / a.iloc[i] <= 0.1:
                t["fam"] += "m"  # marginal breakout
    return out


rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    cs = cands(crypto)
    base = {"trendC": 0, "rsi2": 0, "rsi2C": 0}
    for nm, sc in (("現行", {"trendAm": 1.0, "trendBm": 0.5}), ("勉強突破不做", {"trendAm": 0, "trendBm": 0}),
                   ("勉強突破減半（A 半倉、B 不做）", {"trendAm": 0.5, "trendBm": 0}), ("只有 B 的勉強突破不做", {"trendAm": 1.0, "trendBm": 0})):
        r = B.account(cs, heat_us=0.0, scale={**base, **sc})
        rows.append({"universe": label, "variant": nm, **{k: v for k, v in r.items() if k not in ("y2022", "y2025")}})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
