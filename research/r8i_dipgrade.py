"""R8i: the core account with graded dips: score = quiet volume (< 0.8x) + well above the 200-day (> 30%) + BTC's RSI(2)
< 10. Score >= 2 full risk, 1 half, 0 skipped; vs all dips at half risk. B-grade trend gate on BTC's vote kept."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r8e_budgets as B  # noqa: E402
from r1_crypto import NOW, vote  # noqa: E402
from r2_us import rsi  # noqa: E402
bv, br2 = vote(P8.BTC), rsi(P8.BTC, 2)
P8.SCALE.update({"cdipA": 1.0, "cdipB": 0.5}); P8.PRIO.update({"cdipA": 1, "cdipB": 2})
OFF = {"trendC": 0, "rsi2": 0, "rsi2C": 0}
rows = []
for label, crypto in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛", P8.CR)):
    base = [t for t in P8.candidates(crypto, {}) if not (t["fam"] == "trendB" and t["mk"] != "BTC" and float(bv.reindex(t["f"].index).ffill().iloc[t["i"]]) < 0)]
    graded = []
    for t in base:
        if t["fam"] != "cdip":
            graded.append(t); continue
        f, i = t["f"], t["i"]
        c = f.Close
        vr = float((f.Volume / f.Volume.rolling(20).mean().shift(1)).iloc[i])
        above = float((c / c.rolling(200).mean() - 1).iloc[i])
        b2 = float(br2.reindex(f.index).ffill().iloc[i])
        sc = int(vr < 0.8) + int(above > 0.3) + int(b2 < 10)
        if sc >= 2:
            graded.append({**t, "fam": "cdipA"})
        elif sc == 1:
            graded.append({**t, "fam": "cdipB"})
    for nm, cs in (("超跌全部半倉（現行）", base), ("超跌分級（2+ 全倉、1 半倉、0 不做）", graded)):
        rows.append({"universe": label, "variant": nm, **B.account(cs, heat_cr=6.0, heat_us=0.0, scale=OFF)})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
