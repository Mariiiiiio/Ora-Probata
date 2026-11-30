"""R28: the crypto-style plans on Pionex's commodity perps (XAU, XAG, WTI, BRENTOIL). Yahoo continuous futures
(GC=F, SI=F, CL=F, BZ=F) and ETFs (GLD, SLV, USO, BNO) as the long history. Signals: the 20/50/100 vote (long when fully
long, short when fully short; out at the first close back across an average; 1.5 ATR stop) and the RSI(2) < 5 dip above
the 200-day (out at the first close above the 5-day, 10 days max). Costs 0.07%/side plus 5%/yr funding. Halves
2000-12 / 2013-26. Usage: python research/r28_commodities.py"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
cache = D / "commodities.pkl"
NAMES = {"GC=F": "黃金期貨", "SI=F": "白銀期貨", "CL=F": "WTI 期貨", "BZ=F": "布蘭特期貨", "GLD": "黃金 ETF", "SLV": "白銀 ETF", "USO": "原油 ETF", "BNO": "布蘭特 ETF"}
if cache.exists():
    C = pd.read_pickle(cache)
else:
    df = yf.download(list(NAMES), start="1999-01-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    C = {t: df[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"]) for t in NAMES}
    C = {t: f[(f.Close > 0) & (f.High >= f.Low)] for t, f in C.items()}
    pd.to_pickle(C, cache)
FEE, FUND = 0.0007, 0.05 / 365
rows, trades = [], []
for t, f in C.items():
    c, a = f.Close, atr(f)
    an = a.to_numpy()
    v = vote(c)
    sets = {"trend long": simulate(f, ((v == 1) & (v.shift(1) != 1)).to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=FEE, fund=FUND),
            "trend short": simulate(f, ((v == -1) & (v.shift(1) != -1)).to_numpy(), -1, (v > -1).to_numpy(), an, sl=1.5, fee=FEE, fund=FUND),
            "dip": simulate(f, first((c > c.rolling(200).mean()) & (rsi(c, 2) < 5)).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an,
                            max_hold=10, fee=FEE, fund=FUND)}
    for nm, ts in sets.items():
        for x in ts:
            trades.append({"t": t, "set": nm, "day": x["t"], "ret": x["ret"], "hold": x["hold"]})
        s = stats(ts)
        if s["n"]:
            h1 = [x["ret"] for x in ts if x["t"] < pd.Timestamp("2013-01-01")]
            h2 = [x["ret"] for x in ts if x["t"] >= pd.Timestamp("2013-01-01")]
            rows.append({"inst": NAMES[t], "set": nm, "n": s["n"], "win": s["win"], "avg": s["avg"], "pf": s["pf"], "t": s["t"], "hold": s["hold"],
                         "h1": np.mean(h1) if h1 else np.nan, "h2": np.mean(h2) if h2 else np.nan, "worst": s["worst"]})
R = pd.DataFrame(rows)
pd.set_option("display.width", 220)
print("history:", {NAMES[t]: f"{f.index[0].date()}..{f.index[-1].date()}" for t, f in C.items()})
print(R.round(4).to_string(index=False))
T = pd.DataFrame(trades)
T.to_pickle(D / "r28.pkl")
