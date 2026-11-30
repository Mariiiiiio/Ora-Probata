"""R20: the US RSI(2) dip as plans run it (close above the 200-day, RSI(2) < 5, SPY above its 200-day, out at the first
close above the 5-day average). (1) a limit k ATR under the signal close, good for 1-3 sessions, instead of buying the
close; (2) which facts known at the signal close rank the trades (only one or two fit the US budget at a time).
Usage: python research/r20_rsi2_entry.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
data = {k: f[f.index >= "2005-01-01"] for k, f in pd.read_pickle(D / "us.pkl").items()}
data = {k: f for k, f in data.items() if len(f) >= 400}
spy = data["SPY"].Close
spy_up = spy > spy.rolling(200).mean()
spy_r2 = rsi(spy, 2)
sig_count = {}
rows = []
for t, f in data.items():
    o, h, l, c = (f[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    C = f.Close
    a = atr(f).to_numpy()
    ma5 = C.rolling(5).mean().to_numpy()
    r2 = rsi(C, 2)
    cond = (C > C.rolling(200).mean()) & (r2 < 5) & spy_up.reindex(C.index).ffill().fillna(False)
    ent = np.flatnonzero(first(cond).to_numpy())
    drift = float(np.log(C).diff().mean())
    above = (C / C.rolling(200).mean() - 1).to_numpy()
    r1 = (C.pct_change()).to_numpy()
    r5 = (C / C.shift(5) - 1).to_numpy()
    sr2 = spy_r2.reindex(C.index).ffill().to_numpy()
    n = len(c)
    for i in ent:
        if i >= n - 2 or not np.isfinite(a[i]) or a[i] <= 0:
            continue
        row = {"tk": t, "t": f.index[i], "r2": float(r2.iloc[i]), "drop_atr": -r1[i] * c[i - 1] / a[i], "above": above[i], "r5": r5[i],
               "atrp": a[i] / c[i], "spy_r2": sr2[i]}
        for name, k, days in (("close", None, 0), ("L25_1", 0.25, 1), ("L50_1", 0.5, 1), ("L50_2", 0.5, 2), ("L100_2", 1.0, 2), ("L25_3", 0.25, 3)):
            if k is None:
                m, px = i, c[i]
            else:
                want = c[i] - k * a[i]
                m = next((m for m in range(i + 1, min(n, i + 1 + days)) if l[m] <= want), None)
                if m is None:
                    row[name] = np.nan
                    continue
                px = min(o[m], want)
            j = m if (k is not None and c[m] > ma5[m]) else next((j for j in range(m + 1, n) if c[j] > ma5[j]), n - 1)
            hold = max(j - m, 1)
            ret = c[j] / px - 1 - 2 * FEE - FUND * hold
            row[name] = ret
            if name == "close":
                row["excess"] = ret - (np.exp(drift * hold) - 1)
                row["hold"] = hold
        rows.append(row)
T = pd.DataFrame(rows)
T["half"] = np.where(T.t < "2016-01-01", "2005-15", "2016-26")
T["day_n"] = T.groupby("t").tk.transform("size")  # how many names signalled the same day
T["news"] = T.drop_atr > 2.5
T.to_pickle(D / "r20.pkl")
pd.set_option("display.width", 220)
print("signals", len(T), T.t.min().date(), "..", T.t.max().date())
print("\n(1) entry: fill rate, average per fill, average per signal (unfilled = 0), by half")
for name in ("close", "L25_1", "L50_1", "L50_2", "L100_2", "L25_3"):
    x = T[name]
    out = {"fill": x.notna().mean(), "per_fill": x.mean(), "win": (x.dropna() > 0).mean(), "per_signal": x.fillna(0).mean(),
           "t": x.mean() / (x.std(ddof=1) / np.sqrt(x.notna().sum()))}
    for hname, g in T.groupby("half"):
        out[hname] = g[name].fillna(0).mean()
    print(f"  {name:7s}", {k: round(float(v), 4) for k, v in out.items()})
print("\n(2) ranking features (buy at the close; quintiles of each, per half)")
base = T[~T.news]
for k in ("r2", "drop_atr", "above", "r5", "atrp", "spy_r2", "day_n"):
    try:
        q = pd.qcut(base[k].rank(method="first"), 5, labels=False)
    except ValueError:
        continue
    g = base.groupby([q, "half"]).close.mean().unstack()
    g["n"] = base.groupby(q).size()
    g["lo"], g["hi"] = base.groupby(q)[k].min(), base.groupby(q)[k].max()
    print(f"  {k}:\n", g.round(4).to_string())
