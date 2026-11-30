"""R4b: grade the crypto trend longs by two conditions that were better in BOTH halves in R4:
entry-day volume at least its 20-day average, and price within 20% of its 90-day high."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r4_filters as F  # noqa: E402  (runs R4's tables on import; fine for a research script)
from r1_crypto import NOW  # noqa: E402
from sim import curve_stats, stats  # noqa: E402

G = {"兩者皆是": lambda x: (x.vr >= 1.0) & (x.dd90 > -0.2), "只有一項": lambda x: (x.vr >= 1.0) ^ (x.dd90 > -0.2),
     "兩者皆非": lambda x: (x.vr < 1.0) & (x.dd90 <= -0.2), "至少一項": lambda x: (x.vr >= 1.0) | (x.dd90 > -0.2)}
rows = []
for nm, g in G.items():
    ts, P = F.run(1, g)
    now = [t for t in ts if t["coin"] in NOW]
    yrs = pd.Series([t["ret"] for t in ts], index=pd.to_datetime([t["t"] for t in ts]))
    rows.append({"grade": nm, **{k: v for k, v in F.row(nm, ts, P).items() if k != "filter"}, "now_n": len(now),
                 "now_avg": np.mean([t["ret"] for t in now]) if now else None,
                 "yr_pos": float((yrs.groupby(yrs.index.year).mean() > 0).mean())})
print(pd.DataFrame(rows).round(3).to_string(index=False))
