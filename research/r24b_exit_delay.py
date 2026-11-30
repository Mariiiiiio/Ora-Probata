"""R24b: what does leaving late cost? Crypto trend and dip trades exit at a daily close (00:00 UTC); a person in Europe
may sell hours later. Exit at the close vs N hours after it (hourly candles, last ~2 years, the 20 streamed coins).
Entries at the signal close. Usage: python research/r24b_exit_delay.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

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
    if c not in DY:
        continue
    f = DY[c][DY[c].index >= "2023-06-01"]
    cl, a = f.Close, atr(f)
    an = a.to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False)
    v = vote(cl)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = cl / cl.rolling(90).max() - 1
    ent = (v == 1) & (v.shift(1) != 1) & reg & ((vr >= 1.0).astype(int) + (dd90 > -0.2).astype(int) >= 1)
    fams = [("trend", simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365))]
    cond = (cl > cl.rolling(200).mean()) & (rsi(cl, 2) < 5) & reg
    fams.append(("dip", simulate(f, first(cond).to_numpy(), 1, (cl > cl.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365)))
    hc = h.Close
    if hc.index.tz is None:
        hc.index = hc.index.tz_localize("UTC")
    for fam, ts in fams:
        for t in ts:
            if t["why"] not in ("signal", "time") or t["j"] <= t["i"]:
                continue  # stops fill intraday: no close to be late for
            t1 = pd.Timestamp(f.index[t["j"]]).tz_localize("UTC") + pd.Timedelta(days=1)  # the exit close's time
            if t1 not in hc.index:
                continue
            row = {"coin": c, "fam": fam, "base": t["px_exit"] / t["px"] - 1 - FEE}
            for k in (1, 4, 8, 12, 24):
                tk = t1 + pd.Timedelta(hours=k)
                row[f"h{k}"] = float(hc.loc[tk]) / t["px"] - 1 - FEE if tk in hc.index else np.nan
            rows.append(row)
T = pd.DataFrame(rows)
pd.set_option("display.width", 200)
for fam, g in T.groupby("fam"):
    cols = ["base", "h1", "h4", "h8", "h12", "h24"]
    print(f"\n{fam}: n={len(g)} (close-rule and time exits only)")
    print(pd.DataFrame({k: {"avg": g[k].mean(), "median": g[k].median(), "win": (g[k] > 0).mean(), "diff_vs_close": (g[k] - g.base).mean(),
                            "t_diff": (g[k] - g.base).mean() / ((g[k] - g.base).std(ddof=1) / np.sqrt(g[k].notna().sum()))} for k in cols}).round(4).to_string())
