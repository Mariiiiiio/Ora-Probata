"""R4c: hold times and target-hit odds for the graded crypto trend plans (feeds plans.TREND)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r4_filters as F  # noqa: E402

def describe(nm, ts):
    T = pd.DataFrame(ts)
    rp = (T.ret / T.r).where(T.r != 0)  # risk as a fraction of entry
    mfe_r = T.mfe / rp
    print(nm, {"n": len(T), "win": round(float((T.ret > 0).mean()), 3), "avg": round(float(T.ret.mean()), 4),
               "pf": round(float(T.ret[T.ret > 0].sum() / -T.ret[T.ret <= 0].sum()), 2), "hold": float(T.hold.median()),
               "hit2": round(float((mfe_r >= 2).mean()), 3), "hit5": round(float((mfe_r >= 5).mean()), 3)})

describe("A", F.run(1, lambda x: (x.vr >= 1.0) & (x.dd90 > -0.2))[0])
describe("B", F.run(1, lambda x: (x.vr >= 1.0) ^ (x.dd90 > -0.2))[0])
describe("short weak", F.run(-1, lambda x: x.rs30 <= 0)[0])
# limit entries per grade
import sim
from r1_crypto import FEE, FUND
for nm, g in (("A", lambda x: (x.vr >= 1.0) & (x.dd90 > -0.2)), ("B", lambda x: (x.vr >= 1.0) ^ (x.dd90 > -0.2)), ("S", lambda x: x.rs30 <= 0)):
    side = -1 if nm == "S" else 1
    fills = n = 0
    for k, f in F.data.items():
        v, a, x = F.V[k], sim.atr(f).to_numpy(), F.FEAT[k]
        reg = F.btc_up.reindex(f.index).ffill().fillna(False)
        ent = (v == side) & (v.shift(1) != side) & (reg if side > 0 else ~reg) & pd.Series(g(x), index=f.index).fillna(False).astype(bool)
        ex = ((v < 1) if side > 0 else (v > -1)).to_numpy()
        ts = sim.simulate(f, ent.to_numpy(), side, ex, a, sl=1.5, fee=FEE, fund=FUND, lim=0.5, lim_days=3)
        n += len(ts); fills += sum(t["why"] != "nofill" for t in ts)
    print(nm, "limit fill", round(fills / n, 3))
