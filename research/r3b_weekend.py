"""R3b: the weekend reversal on Pionex stock perps, stress-tested.
Signal time (perp only, no hedge venue): Saturday 12:00 / Sunday 12:00 / Sunday 17:00 New York.
Exit: Monday 05:00 (pre-market), 09:00, 10:00, 16:00. Halves of the sample, per stock, per weekend clustering,
and weekday nights (20:00 -> 04:00, when only thin overnight venues trade)."""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "pionex_60M.pkl")
Y = pd.read_pickle(D / "us.pkl")
NY = "America/New_York"
COST = 0.0016  # 0.05% taker + slippage, both sides, on a perp


def px(f, ts):
    k = ts - pd.Timedelta(hours=1)
    return float(f.Close.loc[k]) if k in f.index else np.nan


rows, nights = [], []
for s, f in H.items():
    if not s.endswith("X_USDT_PERP"):
        continue
    t = s[:-11]
    f = f.copy()
    f.index = f.index.tz_convert(NY)
    y = Y[t][Y[t].index >= f.index[0].tz_localize(None).normalize()]
    days = list(y.index)
    for prev, day in zip(days[:-1], days[1:]):
        c_prev, o = float(y.Close.loc[prev]), float(y.Open.loc[day])
        d0, p0 = pd.Timestamp(day).tz_localize(NY), pd.Timestamp(prev).tz_localize(NY)
        ex = {k: px(f, d0 + pd.Timedelta(hours=h)) for k, h in (("05", 5), ("09", 9), ("10", 10), ("16", 16))}
        if (day - prev).days > 1:
            for nm, back in (("sat12", pd.Timedelta(days=2) - pd.Timedelta(hours=12)), ("sun12", pd.Timedelta(days=1) - pd.Timedelta(hours=12)),
                             ("sun17", pd.Timedelta(days=1) - pd.Timedelta(hours=17))):
                st = d0 - back
                if st <= p0 + pd.Timedelta(hours=16):
                    continue
                ps = px(f, st)
                rows.append({"t": t, "day": day, "sig": nm, "w": ps / c_prev - 1, **{f"r{k}": v / ps - 1 for k, v in ex.items()},
                             "ropen": o / ps - 1})
        else:  # weekday night: the move into 20:00 (after-hours, hedgeable) and what the perp does until 04:00 / 09:00
            p20, p04 = px(f, p0 + pd.Timedelta(hours=20)), px(f, d0 + pd.Timedelta(hours=4))
            nights.append({"t": t, "day": day, "w": p20 / c_prev - 1, "r04": p04 / p20 - 1, "r09": ex["09"] / p20 - 1})
W, N = pd.DataFrame(rows).replace([np.inf, -np.inf], np.nan), pd.DataFrame(nights).replace([np.inf, -np.inf], np.nan)


def slope(y, x):
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    if len(y) < 10:
        return (len(y), np.nan, np.nan)
    b = np.polyfit(x, y, 1)
    res = y - np.polyval(b, x)
    return (len(y), round(float(b[0]), 3), round(float(b[0] / np.sqrt(res.var(ddof=2) / ((x - x.mean()) ** 2).sum())), 2))


def cluster_t(r: pd.Series, g: pd.Series) -> float:
    """t-stat with weekends as clusters (a crypto crash weekend moves every perp at once)."""
    m = r.groupby(g).mean()
    return float(m.mean() / (m.std(ddof=1) / np.sqrt(len(m)))) if len(m) > 2 else np.nan


print("weekends:", W.day.nunique(), "rows:", len(W))
print("\nslope of the later move on the weekend move (negative = reversal); n, slope, t")
for sig in ("sat12", "sun12", "sun17"):
    Z = W[W.sig == sig]
    print(f"  signal {sig}: " + "  ".join(f"->{k}: {slope(Z[k].to_numpy(), Z.w.to_numpy())}" for k in ("r05", "r09", "r10", "r16", "ropen")))
Z = W[W.sig == "sun17"].copy()
mid = Z.day.sort_values().iloc[len(Z) // 2]
for nm, part in (("first half", Z[Z.day < mid]), ("second half", Z[Z.day >= mid])):
    print(f"  sun17 {nm} ({part.day.min():%Y-%m}..{part.day.max():%Y-%m}): ->r09 {slope(part.r09.to_numpy(), part.w.to_numpy())}")
print("\nfade |w| > threshold, signal Sun 17:00, exit Mon 09:00 (pre-market) | cost 0.16% | t clustered by weekend")
for th in (0.01, 0.015, 0.02, 0.03):
    q = Z[(Z.w.abs() > th) & Z.r09.notna()]
    r = -np.sign(q.w) * q.r09 - COST
    print(f"  |w|>{th:.1%}: n={len(r)} weekends={q.day.nunique()} avg={r.mean():+.4f} med={r.median():+.4f} win={(r > 0).mean():.2f} "
          f"t={r.mean() / (r.std(ddof=1) / np.sqrt(len(r))):+.2f} t_cluster={cluster_t(r, q.day):+.2f}")
q = Z[(Z.w.abs() > 0.02) & Z.r09.notna()]
r = (-np.sign(q.w) * q.r09 - COST).rename("r")
print("\n  by stock (|w|>2%):", q.assign(r=r).groupby("t").r.agg(["size", "mean"]).round(4).sort_values("size", ascending=False).head(12).to_dict("index"))
print("  by direction: up-moves faded", round(float(r[q.w > 0].mean()), 4), len(r[q.w > 0]), "| down-moves faded", round(float(r[q.w < 0].mean()), 4), len(r[q.w < 0]))
print("\nweekday nights: move into 20:00 vs 20:00 -> 04:00 / 09:00:", "r04", slope(N.r04.to_numpy(), N.w.to_numpy()), "r09", slope(N.r09.to_numpy(), N.w.to_numpy()))
W.to_pickle(D / "r3b.pkl")
