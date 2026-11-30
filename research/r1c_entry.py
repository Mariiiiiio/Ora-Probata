"""R1c: buy at the signal close, or rest a limit order lower? Missed trades count as zero."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE, FUND, vote  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

data = pd.read_pickle(Path(__file__).parent / "data" / "crypto.pkl")
btc = data["BTC"].Close
btc_up = btc > btc.rolling(200).mean()
rows = []
for side in (1, -1):
    for lim, days in ((None, 0), (0.25, 1), (0.25, 3), (0.5, 1), (0.5, 3), (1.0, 3), (1.0, 5)):
        ts_all, pnl = [], []
        for name, f in data.items():
            f = f[f.index >= "2017-01-01"]
            if len(f) < 300:
                continue
            v, a = vote(f.Close), atr(f).to_numpy()
            reg = btc_up.reindex(f.index).ffill().fillna(False)
            ent = (v == side) & (v.shift(1) != side) & (reg if side > 0 else ~reg)
            ex = ((v < 1) if side > 0 else (v > -1)).to_numpy()
            ts = simulate(f, ent.to_numpy(), side, ex, a, sl=1.5, fee=FEE, fund=FUND, lim=lim, lim_days=days)
            ts_all += ts
            pnl.append(daily_pnl(f, [t for t in ts if t["why"] != "nofill"], gross=True))
        filled = [t for t in ts_all if t["why"] != "nofill"]
        P = book(pnl)
        rows.append({"side": side, "lim_atr": lim, "days": days, "signals": len(ts_all), "fill": len(filled) / len(ts_all),
                     "avg_per_signal": float(np.mean([t["ret"] for t in ts_all])), **{k: v for k, v in stats(filled).items() if k in ("win", "avg", "pf")},
                     **curve_stats(P), "sh2": curve_stats(P[P.index >= "2022-01-01"])["sharpe"]})
pd.set_option("display.width", 250)
print(pd.DataFrame(rows).round(4).to_string(index=False))
