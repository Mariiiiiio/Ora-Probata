"""R8g: the core account (trend A/B + dips, 1% risk, 6% heat) with and without the BTC-vote gate on B-grade alt trades."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r8e_budgets as B  # noqa: E402
from r1_crypto import NOW, vote  # noqa: E402
bv = vote(P8.BTC)
OFF = {"trendC": 0, "rsi2": 0, "rsi2C": 0}
rows = []
for label, crypto in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛", P8.CR)):
    cands = P8.candidates(crypto, {})
    gated = [t for t in cands if not (t["fam"] == "trendB" and t["mk"] != "BTC" and float(bv.reindex(t["f"].index).ffill().iloc[t["i"]]) < 0)]
    for nm, cs in (("現行（不擋）", cands), ("B 級需 BTC 不偏空", gated)):
        rows.append({"universe": label, "variant": nm, **B.account(cs, heat_cr=6.0, heat_us=0.0, scale=OFF)})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
