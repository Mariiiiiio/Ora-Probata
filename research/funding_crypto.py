"""Funding history of the 40 plan coins' Pionex perps -> data/funding_pionex_crypto.pkl, and the annualized averages
(research assumed 10%/yr for crypto longs). Paced at ~3 requests/second. Usage: python research/funding_crypto.py"""
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import paper as P  # noqa: E402
from ora_probata import radar as R  # noqa: E402

D = Path(__file__).parent / "data"
cache = D / "funding_pionex_crypto.pkl"


def history(sym: str) -> pd.Series:
    rows, end = [], None
    for _ in range(40):
        r = P._get(f"/market/fundingRates?symbol={sym}&limit=100" + (f"&endTime={end}" if end else ""))["rates"]
        new = [x for x in r if not rows or x["fundingTime"] < rows[-1]["fundingTime"]]
        if not new:
            break
        rows += new
        end = min(x["fundingTime"] for x in r) - 1
        time.sleep(0.35)
    return pd.Series({pd.Timestamp(x["fundingTime"], unit="ms", tz="UTC"): float(x["fundingRate"]) for x in rows}).sort_index()


if cache.exists():
    F = pd.read_pickle(cache)
else:
    F = {}
    for c in R.PLAN_COINS:
        try:
            F[c] = history(f"{c}_USDT_PERP")
        except Exception as e:
            print("skip", c, e, flush=True)
    pd.to_pickle(F, cache)
rows = []
for c, x in F.items():
    if len(x) < 20:
        continue
    ivl = float(pd.Series(x.index).diff().dt.total_seconds().median()) / 3600
    rows.append({"coin": c, "ivl_h": ivl, "from": x.index[0].date(), "ann": x.mean() * 8760 / ivl,
                 "ann_365d": x[x.index >= x.index[-1] - pd.Timedelta(days=365)].mean() * 8760 / ivl, "pos": (x > 0).mean()})
S = pd.DataFrame(rows).set_index("coin")
pd.set_option("display.width", 200)
print("coins:", len(S), "| intervals:", S.ivl_h.round(1).value_counts().to_dict())
print("annualized funding for longs: median", round(S.ann.median(), 4), "mean", round(S.ann.mean(), 4), "| last 365 days median", round(S.ann_365d.median(), 4))
print(S.sort_values("ann").round(3).to_string())
