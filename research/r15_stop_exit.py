"""R15: can the trend plan's close-based exit (the first close under any of the 20/50/100-day averages) be replaced by a
resting stop order at that level, moved every day, so nobody has to be awake at 00:00 UTC? The close is under the n-day
average (itself included) exactly when it is under the mean of the prior n-1 closes, so the level is known a day ahead.
Same entries as the live plan (vote turns +1, BTC above its 200-day, grades A/B), 1.5 ATR initial stop."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from sim import atr, curve_stats  # noqa: E402
D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up = btc > btc.rolling(200).mean()
FEE, FUND = 0.0007, 0.10 / 365

def trades(f, mode, buffer=0.0):
    c, o, h, l = (f[k].to_numpy(float) for k in ("Close", "Open", "High", "Low"))
    a = atr(f).to_numpy()
    s = f.Close
    v = vote(s).to_numpy()
    lvl = np.max(np.vstack([s.rolling(n - 1).mean().to_numpy() for n in (20, 50, 100)]), axis=0)  # tomorrow's exit level, known at today's close
    vr = (f.Volume / f.Volume.rolling(20).mean().shift(1)).to_numpy()
    dd90 = (s / s.rolling(90).max() - 1).to_numpy()
    reg = up.reindex(f.index).ffill().fillna(False).to_numpy()
    out, i = [], 1
    while i < len(c) - 1:
        if not (v[i] == 1 and v[i - 1] != 1 and reg[i] and np.isfinite(a[i]) and (vr[i] >= 1) + (dd90[i] > -0.2) >= 1):
            i += 1; continue
        px, stop = c[i], c[i] - 1.5 * a[i]
        j, fill = i, None
        while j < len(c) - 1:
            j += 1
            st = max(stop, lvl[j - 1] * (1 - buffer)) if mode == "stop" else stop
            if o[j] <= st:
                fill = o[j]; break
            if l[j] <= st:
                fill = st; break
            if mode == "close" and v[j] < 1:
                fill = c[j]; break
        fill = c[j] if fill is None else fill
        out.append({"ret": fill / px - 1 - 2 * FEE - FUND * (j - i), "i": i, "j": j, "t": f.index[i]})
        i = j + 1
    return out

for mode, buf in (("close", 0.0), ("stop", 0.0), ("stop", 0.01), ("stop", 0.02)):
    allt = []
    for k, f in cr.items():
        allt += trades(f, mode, buf)
    r = np.array([t["ret"] for t in allt])
    h1 = np.array([t["ret"] for t in allt if t["t"] < pd.Timestamp("2022-01-01")]); h2 = np.array([t["ret"] for t in allt if t["t"] >= pd.Timestamp("2022-01-01")])
    hold = np.median([t["j"] - t["i"] for t in allt])
    print(f"{mode:5s} buffer {buf:.0%}: n={len(r)} avg={r.mean():+.4f} med={np.median(r):+.4f} win={(r > 0).mean():.2f} hold={hold:.0f}d | 2017-21 {h1.mean():+.4f} | 2022-26 {h2.mean():+.4f}")
