"""R20d: the graded US RSI(2) dip (r20b) on the Pionex stock perps that were NOT in the design set (58 names: AI and
crypto-miner small caps, recent IPOs, sector/country ETFs, commodities). Their full Yahoo history since 2010.
Usage: python research/r20d_pionex_universe.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).parent))
with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402

D = Path(__file__).parent / "data"
cache = D / "us_pionex_long.pkl"
us = pd.read_pickle(D / "us.pkl")
names = sorted(set(pd.read_pickle(D / "us_more_daily.pkl")) - set(us))
if cache.exists():
    L = pd.read_pickle(cache)
else:
    df = yf.download(names, start="2010-01-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    L = {}
    for t in names:
        try:
            f = df[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(f) >= 300:
            L[t] = f
    pd.to_pickle(L, cache)
print("names with 300+ days:", len(L), "of", len(names))
data = {**L, "SPY": us["SPY"]}
X = pd.DataFrame([{k: v for k, v in x.items() if k != "f"} for x in G.signals(data, "2011-01-01") if x["mk"] != "SPY"])
X["kind"] = np.where(X.mk.isin(["BNO", "CPER", "GSG", "UNG", "URA", "EWJ", "EWY", "EWZ", "VGK", "SOXX"]), "ETF", "stock")
X["rn"] = X.ret / X.atrp
pd.set_option("display.width", 200)
for nm, g in (("not news", X[~X.news]), ("news", X[X.news])):
    print(f"\n{nm}: by score")
    print(g.groupby(["kind", "score"]).agg(n=("ret", "size"), avg=("ret", "mean"), rn=("rn", "mean"), win=("ret", lambda x: (x > 0).mean()),
                                         excess=("excess", "mean")).round(4).to_string())
A = X[(X.score >= 2) & ~X.news]
W = X[(X.score <= 1) & ~X.news]
for nm, g in (("A (2-3, not news)", A), ("weak (0-1)", W)):
    t = g.excess.mean() / (g.excess.std(ddof=1) / np.sqrt(len(g)))
    print(f"{nm}: n={len(g)} avg={g.ret.mean():+.4f} win={(g.ret > 0).mean():.3f} excess={g.excess.mean():+.4f} t={t:.1f} | "
          f"by period: {g.groupby(g.t.dt.year >= 2020).ret.mean().round(4).to_dict()}")
print("A by name (n>=8):", A.groupby("mk").ret.agg(["size", "mean"]).query("size >= 8").sort_values("mean").round(4).to_dict("index"))
