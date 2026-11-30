"""R3: do Pionex stock perps misprice the hours the US market is shut?
Weekend: the perp's move from Friday's official close to Sunday 17:00 New York (before index futures reopen, no venue to
hedge on) vs what it does next, to Monday 10:00 (after the open, when arbitrage ties it back to the stock).
Weekday: the perp at 09:00 (pre-market) vs 10:00, against the move implied since the last close.
Also: does BTC's weekend move leak into COIN / MSTR late? Data: Pionex 1H perp candles (research/pionex_hist.py),
Yahoo daily opens and closes. Usage: python research/r3_offhours.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "pionex_60M.pkl")
Y = pd.read_pickle(D / "us.pkl")
NY = "America/New_York"


def at(f: pd.DataFrame, ts: pd.Timestamp):
    """Close of the 1H bar that ENDS at ts (bars are stamped by their open)."""
    k = ts - pd.Timedelta(hours=1)
    return float(f.Close.loc[k]) if k in f.index else np.nan


rows = []
btc = H["BTC_USDT_PERP"].copy()
btc.index = btc.index.tz_convert(NY)
for s, f in H.items():
    if not s.endswith("X_USDT_PERP"):
        continue
    t = s[:-len("X_USDT_PERP")]
    if t not in Y:
        continue
    f = f.copy()
    f.index = f.index.tz_convert(NY)
    y = Y[t][Y[t].index >= f.index[0].tz_localize(None).normalize()]
    days = list(y.index)
    for prev, day in zip(days[:-1], days[1:]):
        c_prev, o, c = float(y.Close.loc[prev]), float(y.Open.loc[day]), float(y.Close.loc[day])
        d0 = pd.Timestamp(day).tz_localize(NY)
        p0900, p1000, p1600 = at(f, d0 + pd.Timedelta(hours=9)), at(f, d0 + pd.Timedelta(hours=10)), at(f, d0 + pd.Timedelta(hours=16))
        gap_days = (day - prev).days
        row = {"t": t, "day": day, "weekend": gap_days > 1, "c_prev": c_prev, "open": o, "close": c,
               "g_perp": p0900 / c_prev - 1, "g_open": o / c_prev - 1, "r_conv": p1000 / p0900 - 1, "r_day": p1600 / p0900 - 1}
        if gap_days > 1:  # Sunday 17:00 NY: perp only, futures still shut
            sun = d0 - pd.Timedelta(days=1) + pd.Timedelta(hours=17)
            psun = at(f, sun)
            row.update(w=psun / c_prev - 1, r_next=p1000 / psun - 1, r_open=o / psun - 1,
                       btc_w=at(btc, sun) / at(btc, pd.Timestamp(prev).tz_localize(NY) + pd.Timedelta(hours=16)) - 1)
        rows.append(row)
X = pd.DataFrame(rows).replace([np.inf, -np.inf], np.nan)
X.to_pickle(D / "r3.pkl")


def ols(y, x):
    ok = np.isfinite(y) & np.isfinite(x)
    y, x = y[ok], x[ok]
    b = np.polyfit(x, y, 1)
    res = y - np.polyval(b, x)
    se = np.sqrt(res.var(ddof=2) / ((x - x.mean()) ** 2).sum())
    return {"n": int(ok.sum()), "slope": round(float(b[0]), 3), "t": round(float(b[0] / se), 2), "r2": round(float(np.corrcoef(x, y)[0, 1] ** 2), 3)}


pd.set_option("display.width", 200)
print("rows", len(X), "stocks", X.t.nunique(), "days", X.day.nunique(), "weekends", X[X.weekend].day.nunique())
print("\n1) pre-market perp (09:00) vs the open: is the open = the perp's implied gap?")
print("   g_open on g_perp:", ols(X.g_open.to_numpy(), X.g_perp.to_numpy()))
print("   r_conv (09:00->10:00 perp) on g_perp, weekdays:", ols(X[~X.weekend].r_conv.to_numpy(), X[~X.weekend].g_perp.to_numpy()))
print("   r_conv on g_perp, after weekends:", ols(X[X.weekend].r_conv.to_numpy(), X[X.weekend].g_perp.to_numpy()))
print("   r_day (09:00->16:00) on g_perp:", ols(X.r_day.to_numpy(), X.g_perp.to_numpy()))
W = X[X.weekend].copy()
# market-adjust with the same-day average of all stocks (removes the common Monday move)
for k in ("w", "r_next", "r_open"):
    W[k + "_x"] = W[k] - W.groupby("day")[k].transform("mean")
print("\n2) weekend perp move (Fri close -> Sun 17:00) vs what follows (Sun 17:00 -> Mon 10:00)")
print("   raw:", ols(W.r_next.to_numpy(), W.w.to_numpy()))
print("   cross-sectional (minus the day's average):", ols(W.r_next_x.to_numpy(), W.w_x.to_numpy()))
print("   to the official open:", ols(W.r_open.to_numpy(), W.w.to_numpy()))
for t in ("COIN", "MSTR", "CRCL"):
    Z = W[W.t == t]
    print(f"\n3) {t}: BTC weekend move vs the perp's later catch-up", ols(Z.r_next.to_numpy(), Z.btc_w.to_numpy()),
          "| perp's own weekend move vs BTC's", ols(Z.w.to_numpy(), Z.btc_w.to_numpy()))
# a tradeable version: fade (or follow) big weekend moves, Sun 17:00 -> Mon 10:00, 0.16% round trip
print("\n4) trade the weekend move: sign rule, |w| above a threshold, cost 0.16%")
for th in (0.0, 0.01, 0.02, 0.03, 0.05):
    Z = W[W.w.abs() > th].dropna(subset=["r_next"])
    for nm, sgn in (("follow", 1), ("fade", -1)):
        r = sgn * np.sign(Z.w) * Z.r_next - 0.0016
        print(f"   |w|>{th:.0%} {nm}: n={len(r)} avg={r.mean():+.4f} win={(r > 0).mean():.2f} t={r.mean() / (r.std(ddof=1) / np.sqrt(len(r))):+.2f}")
