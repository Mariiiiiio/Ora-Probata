"""R25: what Pionex US stock perps really charge in funding (research assumed 5%/yr for longs), overall and while the
plans hold: after earnings gap-ups (15 sessions), RSI(2) dips (to the first close above the 5-day), and at random.
Funding prints from research/funding_us.py. Usage: python research/r25_funding_us.py"""
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(__file__).parent / "data"
F = {s: x for s, x in pd.read_pickle(D / "funding_us.pkl").items() if len(x) > 20}
Y = {**pd.read_pickle(D / "us_more_daily.pkl"), **pd.read_pickle(D / "us.pkl")}
E = pd.read_pickle(D / "earnings.pkl")
rows = []
for s, x in F.items():
    ivl = float(pd.Series(x.index).diff().dt.total_seconds().median()) / 3600
    rows.append({"sym": s, "n": len(x), "ivl_h": ivl, "ann": x.mean() * 8760 / ivl, "start": x.index[0].date(),
                 "pos_share": (x > 0).mean(), "ann_last90": x[x.index >= x.index[-1] - pd.Timedelta(days=90)].mean() * 8760 / ivl})
S = pd.DataFrame(rows).set_index("sym")
pd.set_option("display.width", 200)
print("perps:", len(S), "| funding interval (h):", S.ivl_h.round(1).value_counts().to_dict())
print("annualized average funding per perp: median", round(S.ann.median(), 4), "mean", round(S.ann.mean(), 4),
      "quartiles", S.ann.quantile([0.1, 0.25, 0.75, 0.9]).round(4).to_dict())
print("last 90 days: median", round(S.ann_last90.median(), 4), "| share of prints > 0:", round(S.pos_share.median(), 3))
print("most expensive for longs:", S.ann.sort_values().tail(8).round(3).to_dict())


def paid(sym, t0, t1):
    """Sum of funding prints a long pays between t0 and t1 (UTC)."""
    x = F.get(sym)
    return float(x[(x.index > t0) & (x.index <= t1)].sum()) if x is not None else np.nan


# earnings gap-ups in the Pionex era: long from the reaction day's open (09:30 New York) for 15 sessions
ev = []
for t, e in E.items():
    sym, f = f"{t}X_USDT_PERP", Y.get(t)
    if sym not in F or f is None:
        continue
    idx = f.index
    for ts in e.index:
        local = ts.tz_convert("America/New_York")
        day = pd.Timestamp(local.date())
        later = idx[idx > day]
        fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
        if fd is None or fd < F[sym].index[0].tz_localize(None) or (k := idx.get_loc(fd)) < 60 or k + 15 >= len(idx):
            continue
        gap = f.Open.iloc[k] / f.Close.iloc[k - 1] - 1
        if not ((gap >= 0.07 and f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()) or gap >= 0.10):
            continue
        t0 = pd.Timestamp(fd).tz_localize("America/New_York") + pd.Timedelta(hours=9.5)
        t1 = pd.Timestamp(idx[k + 14]).tz_localize("America/New_York") + pd.Timedelta(hours=16)
        ev.append({"sym": sym, "day": fd, "gap": gap, "paid": paid(sym, t0.tz_convert("UTC"), t1.tz_convert("UTC")), "days": (t1 - t0).days})
EV = pd.DataFrame(ev)
if len(EV):
    print(f"\nearnings gap-ups held 15 sessions: n={len(EV)}, funding paid avg {EV.paid.mean():+.4f} (median {EV.paid.median():+.4f}), "
          f"assumed {0.05 / 252 * 15:+.4f}; annualized {EV.paid.mean() * 365 / EV.days.mean():+.3f}")
# random 15-session and 4-day longs on every perp, for comparison
rnd = []
for s, x in F.items():
    for t0 in x.index[::9]:
        rnd.append({"h21": paid(s, t0, t0 + pd.Timedelta(days=21)), "h5": paid(s, t0, t0 + pd.Timedelta(days=5))})
R = pd.DataFrame(rnd)
print(f"random longs: 21 days {R.h21.mean():+.4f} (assumed {0.05 * 21 / 365:+.4f}), 5 days {R.h5.mean():+.4f} (assumed {0.05 * 5 / 365:+.4f})")
S.to_pickle(D / "r25.pkl")
