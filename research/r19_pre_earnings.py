"""R19: the earnings announcement premium. Buy the close N sessions before a report, sell the last close before it
(never holding through the news). 100 US stocks, 2013-2026. Net of 0.16% round trip; vs SPY over the same days."""
from pathlib import Path
import numpy as np, pandas as pd
D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl"); Y = pd.read_pickle(D / "us.pkl"); spy = Y["SPY"].Close
rows = []
for t, e in E.items():
    if t not in Y:
        continue
    f = Y[t]; idx = f.index
    for ts in e.index:
        local = ts.tz_convert("America/New_York"); day = pd.Timestamp(local.date())
        # last close before the news: the report day itself for after-close reports, the session before for pre-open ones
        last = day if local.hour >= 16 and day in idx else idx[idx < day][-1] if (idx < day).any() else None
        if last is None:
            continue
        k = idx.get_loc(last)
        if k < 70:
            continue
        for n in (1, 3, 5, 10):
            i = k - n
            up = f.Close.iloc[i] > f.Close.iloc[i - 50:i].mean()  # known at the entry close (not at the end of the hold)
            r = f.Close.iloc[k] / f.Close.iloc[i] - 1 - 0.0016
            s0, s1 = spy.asof(idx[i]), spy.asof(idx[k])
            rows.append({"t": t, "day": last, "n": n, "ret": r, "ex": r + 0.0016 - (s1 / s0 - 1), "up": up})
T = pd.DataFrame(rows)
mid = T.day.sort_values().iloc[len(T) // 2]
pd.set_option("display.width", 200)
g = T.groupby("n").agg(trades=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()), excess=("ex", "mean"),
                       ex_t=("ex", lambda x: x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))))
h = T.groupby(["n", T.day >= mid]).ex.mean().unstack().rename(columns={False: "ex 前半", True: "ex 後半"})
u = T.groupby(["n", "up"]).ex.mean().unstack().rename(columns={False: "ex 50日線下", True: "ex 50日線上"})
print(pd.concat([g, h, u], axis=1).round(4).to_string())
