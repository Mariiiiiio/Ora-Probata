"""R12: per-trade spread of each live signal family (for the live-vs-research alarm): mean, std and the 5th percentile
of the average of N trades (bootstrap), so the app can tell bad luck from a broken signal."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
rng = np.random.default_rng(0)
cands = P8.candidates(P8.CR, P8.US)
for fam in ("trendA", "trendB", "cdip", "rsi2"):
    r = np.array([t["ret"] for t in cands if t["fam"] == fam])
    q = {n: float(np.percentile(rng.choice(r, (20000, n)).mean(axis=1), 5)) for n in (10, 20, 40)}
    print(fam, {"n": len(r), "mean": round(float(r.mean()), 4), "std": round(float(r.std()), 4), "p5_of_mean": {k: round(v, 4) for k, v in q.items()}})
T = pd.read_pickle(Path(__file__).parent / "data" / "r3c.pkl")  # weekend fades (2% threshold, no tp/stop) as a rough spread
print("weekend", {"n": len(T), "std": round(float(T.ret.std()), 4)})
