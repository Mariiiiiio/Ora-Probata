"""Funding history of every Pionex US stock perp (since listing), saved to data/funding_us.pkl. Research assumed 5%/yr
for US perps; this checks it. Paced at ~3 requests/second (the live server shares the 10/s limit).
Usage: python research/funding_us.py"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import paper as P  # noqa: E402

D = Path(__file__).parent / "data"


def history(sym: str) -> pd.Series:
    rows, end = [], None
    for _ in range(60):
        r = P._get(f"/market/fundingRates?symbol={sym}&limit=100" + (f"&endTime={end}" if end else ""))["rates"]
        new = [x for x in r if not rows or x["fundingTime"] < rows[-1]["fundingTime"]]
        if not new:
            break
        rows += new
        end = min(x["fundingTime"] for x in r) - 1
        time.sleep(0.35)
    return pd.Series({pd.Timestamp(x["fundingTime"], unit="ms", tz="UTC"): float(x["fundingRate"]) for x in rows}).sort_index()


syms = [x["symbol"] for x in P._get("/common/symbols?type=PERP")["symbols"]
        if x["symbol"].endswith("X_USDT_PERP") and int(x.get("basePrecision", 0)) == 2 and int(x.get("quotePrecision", 0)) == 2]
print("stock perps:", len(syms), flush=True)
out = {}
for i, s in enumerate(syms):
    try:
        out[s] = history(s)
    except Exception as e:
        print("skip", s, e, flush=True)
    time.sleep(0.35)
    if i % 20 == 0:
        print(i, s, len(out.get(s, [])), flush=True)
pd.to_pickle(out, D / "funding_us.pkl")
print("saved", len(out))
