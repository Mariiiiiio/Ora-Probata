"""R9: what does acting late cost? Crypto plans fire at the 00:00 UTC close; a person in Europe or the US may act hours
later. Entry at the close vs N hours after it (hourly Yahoo candles, last ~2 years, the 20 streamed coins), and a limit
0.5 ATR below the close resting 72 hours. Exits stay the daily rules (exit day and price from the daily simulation;
a stop hit is measured from the original stop level). Usage: python research/r9_delay.py"""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "crypto_1h.pkl")
DY = pd.read_pickle(D / "crypto.pkl")
btc = DY["BTC"].Close
up = btc > btc.rolling(200).mean()
FEE = 0.0014
rows = []
for c, h in H.items():
    f = DY[c] if c in DY else None
    if f is None:
        continue
    f = f[f.index >= "2023-06-01"]
    cl, a = f.Close, atr(f)
    an = a.to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False)
    v = vote(cl)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = cl / cl.rolling(90).max() - 1
    fams = []
    ent = (v == 1) & (v.shift(1) != 1) & reg & ((vr >= 1.0).astype(int) + (dd90 > -0.2).astype(int) >= 1)
    fams.append(("trend", simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365)))
    cond = (cl > cl.rolling(200).mean()) & (rsi(cl, 2) < 5) & reg
    fams.append(("dip", simulate(f, first(cond).to_numpy(), 1, (cl > cl.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365)))
    hc = h.Close
    for fam, ts in fams:
        for t in ts:
            t0 = (pd.Timestamp(f.index[t["i"]]).tz_localize("UTC") if pd.Timestamp(f.index[t["i"]]).tzinfo is None else pd.Timestamp(f.index[t["i"]])) + pd.Timedelta(days=1)
            if t0 not in hc.index or t["j"] <= t["i"]:
                continue
            px0, out = float(hc.loc[t0]), float(t["px_exit"])
            row = {"coin": c, "fam": fam, "t": t0, "base": out / t["px"] - 1 - FEE}
            for k in (1, 4, 8, 12, 24):
                tk = t0 + pd.Timedelta(hours=k)
                row[f"h{k}"] = out / float(hc.loc[tk]) - 1 - FEE if tk in hc.index else np.nan
            want = t["px"] - 0.5 * an[t["i"]]
            w = h[(h.index > t0) & (h.index <= t0 + pd.Timedelta(hours=72))]
            hit = w[w.Low <= want]
            row["limit"] = out / want - 1 - FEE if len(hit) and hit.index[0] < t0 + pd.Timedelta(days=t["j"] - t["i"]) else np.nan
            rows.append(row)
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
for fam, g in T.groupby("fam"):
    print(f"\n{fam}: n={len(g)}  (average net return per trade; limit counts only filled trades)")
    cols = ["base", "h1", "h4", "h8", "h12", "h24", "limit"]
    print(pd.DataFrame({k: {"avg": g[k].mean(), "median": g[k].median(), "win": (g[k] > 0).mean(), "n": g[k].notna().sum()} for k in cols}).round(4).to_string())
    print("  limit fill rate:", round(g.limit.notna().mean(), 3), "| per signal incl. misses as 0:", round(g.limit.fillna(0).mean(), 4))
