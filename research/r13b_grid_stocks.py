"""R13b: the same grid test on Pionex US stock perps (hourly Pionex candles since ~2025-09, 24/7 prices)."""
import itertools, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from grid import run_grid, spacing_ok  # noqa: E402
D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "pionex_60M.pkl")
rows = []
for s, h in H.items():
    if not s.endswith("X_USDT_PERP"):
        continue
    dc = h.Close.resample("1D").last().dropna()
    vol = dc.pct_change().rolling(30).std()
    starts = h.index[h.index.hour == 0][::2]
    o, hi_, lo_, cl = (h[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    pos = {t: i for i, t in enumerate(h.index)}
    for t0 in starts:
        day = t0.normalize() - pd.Timedelta(days=1)
        sd = vol.get(day, np.nan)
        if not np.isfinite(sd):
            continue
        i0 = pos[t0]
        for days, m, step in itertools.product((7, 14), (1.0, 1.5, 2.0), (0.3, 0.6)):
            j = i0 + days * 24
            if j > len(cl):
                continue
            p0, w = o[i0], m * sd * np.sqrt(days)
            lo, hi = p0 * (1 - w), p0 * (1 + w)
            n = max(2, int(round(2 * w / (step * sd))))
            if not spacing_ok(lo, hi, n, fee=0.0005) or lo <= 0:
                continue
            r = run_grid(o[i0:j], hi_[i0:j], lo_[i0:j], cl[i0:j], lo, hi, n)
            rows.append({"s": s, "days": days, "m": m, "step": step, "ret": r["ret"], "hold": r["hold"], "n": n})
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print("windows", len(T), "markets", T.s.nunique())
print(T.groupby(["days", "m", "step"]).agg(n=("ret", "size"), grids=("n", "median"), avg=("ret", "mean"), med=("ret", "median"),
      win=("ret", lambda x: (x > 0).mean()), hold=("hold", "mean"), p5=("ret", lambda x: x.quantile(0.05))).round(4).to_string())
