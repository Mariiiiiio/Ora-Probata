"""R28b: slow trend following on commodities (the classic CTA horizon): month-end signals, long when the close is above
its 10-month (~210-day) average or the 12-month return is positive (long/flat, and long/short), held a month. Versus
buy and hold. Costs 0.07%/side per change plus 5%/yr funding while in. Usage: python research/r28b_commod_slow.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
C = pd.read_pickle(D / "commodities.pkl")
NAMES = {"GC=F": "黃金期貨", "SI=F": "白銀期貨", "CL=F": "WTI 期貨", "BZ=F": "布蘭特期貨", "GLD": "黃金 ETF", "SLV": "白銀 ETF"}
rows = []
for t, nm in NAMES.items():
    c = C[t].Close
    m = c.resample("ME").last()
    r = m.pct_change()
    sigs = {"10 月均線 多/空手": (m > c.rolling(210).mean().resample("ME").last()).astype(float),
            "12 月動能 多/空手": (m.pct_change(12) > 0).astype(float),
            "12 月動能 多/空": np.sign(m.pct_change(12)).fillna(0.0),
            "買進持有": pd.Series(1.0, m.index)}
    for snm, s in sigs.items():
        pos = s.shift(1).fillna(0.0)
        cost = pos.diff().abs().fillna(0.0) * 0.0007 + pos.abs() * 0.05 / 12
        ret = (pos * r - cost).dropna()
        ret = ret[ret.index >= "2001-01-01"]
        for half, x in (("all", ret), ("-2012", ret[ret.index < "2013-01-01"]), ("2013-", ret[ret.index >= "2013-01-01"])):
            rows.append({"inst": nm, "rule": snm, "half": half, "cagr": (1 + x).prod() ** (12 / len(x)) - 1 if len(x) else np.nan,
                         "sharpe": x.mean() / x.std() * np.sqrt(12) if x.std() > 0 else np.nan, "mdd": ((1 + x).cumprod() / (1 + x).cumprod().cummax() - 1).min()})
R = pd.DataFrame(rows)
pd.set_option("display.width", 220)
print(R.pivot_table(index=["inst", "rule"], columns="half", values=["sharpe", "cagr"]).round(3).to_string())
print(R[R.half == "all"].pivot_table(index=["inst"], columns="rule", values="mdd").round(3).to_string())
