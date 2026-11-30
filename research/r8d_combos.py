"""R8d: which signal families belong in one account (risk 1% per trade, heat 6%)? Every useful combination,
both universes, plus separate heat budgets per asset class."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r8c_alloc as A  # noqa: E402  (prints its own table on import; fine for research)
from r1_crypto import NOW  # noqa: E402
from r2_us import PIONEX  # noqa: E402

ALL = ("trendA", "trendB", "trendC", "cdip", "rsi2", "rsi2C")
SETS = {"A": ("trendA",), "A+B": ("trendA", "trendB"), "A+cdip": ("trendA", "cdip"), "A+rsi2": ("trendA", "rsi2", "rsi2C"),
        "A+B+cdip": ("trendA", "trendB", "cdip"), "A+B+rsi2": ("trendA", "trendB", "rsi2", "rsi2C"), "A+cdip+rsi2": ("trendA", "cdip", "rsi2", "rsi2C"),
        "A+B+cdip+rsi2": ("trendA", "trendB", "cdip", "rsi2", "rsi2C"), "全部": ALL}
rows = []
for label, crypto, us in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}, {k: v for k, v in P8.US.items() if k in PIONEX}), ("廣泛", P8.CR, P8.US)):
    cands = P8.candidates(crypto, us)
    for nm, keep in SETS.items():
        rows.append({"universe": label, "set": nm, **A.account(cands, risk_pct=1.0, drop=tuple(f for f in ALL if f not in keep))})
pd.set_option("display.width", 200)
R = pd.DataFrame(rows)
print(R.round(3).to_string(index=False))
