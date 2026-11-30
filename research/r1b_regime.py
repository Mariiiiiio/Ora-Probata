"""R1b: regime filters for the crypto trend trades, and the outcome distribution of the chosen plan.
Chosen from R1: exit on a close below any of the 20/50/100-day averages (X2), stop 1.5 ATR, no fixed target."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE, FUND, NOW, vote  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402

D = Path(__file__).parent / "data"
data = pd.read_pickle(D / "crypto.pkl")
btc = data["BTC"].Close
btc_up = (btc > btc.rolling(200).mean())


def trades_for(side, filt, sl=1.5, tp=None, part=0.0, trail=None, start="2017-01-01", coins=None):
    out, pnl = [], []
    for name, f in data.items():
        if coins and name not in coins:
            continue
        f = f[f.index >= start]
        if len(f) < 300:
            continue
        v = vote(f.Close)
        a = atr(f).to_numpy()
        ent = (v == side) & (v.shift(1) != side)
        if filt == "btc":
            reg = btc_up.reindex(f.index).ffill().fillna(False)
            ent &= reg if side > 0 else ~reg
        elif filt == "own200":
            m = f.Close.rolling(200).mean()
            ent &= (f.Close > m) if side > 0 else (f.Close < m)
        ex = ((v < 1) if side > 0 else (v > -1)).to_numpy()
        ts = simulate(f, ent.to_numpy(), side, ex, a, sl=sl, tp=tp, part=part, trail=trail, fee=FEE, fund=FUND)
        for t in ts:
            t["coin"] = name
        out += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    return out, book(pnl)


rows = []
for side in (1, -1):
    for filt in ("none", "btc", "own200"):
        for tp, part in ((None, 0.0), (2.0, 0.5), (3.0, 0.5)):
            ts, P = trades_for(side, filt, tp=tp, part=part)
            h1, h2 = P[P.index < "2022-01-01"], P[P.index >= "2022-01-01"]
            rows.append({"side": side, "filter": filt, "tp": tp, **stats(ts), **curve_stats(P), "sh1": curve_stats(h1)["sharpe"],
                         "sh2": curve_stats(h2)["sharpe"], "now_sh": curve_stats(trades_for(side, filt, tp=tp, part=part, coins=NOW)[1])["sharpe"]})
R = pd.DataFrame(rows)
pd.set_option("display.width", 250, "display.max_columns", 30)
print(R[["side", "filter", "tp", "n", "win", "avg", "pf", "hold", "sharpe", "sh1", "sh2", "now_sh", "mdd", "cagr"]].round(3).to_string(index=False))

# outcome distribution of the chosen long and short plans
for side, filt in ((1, "btc"), (1, "none"), (-1, "btc"), (-1, "none")):
    ts, _ = trades_for(side, filt)
    T = pd.DataFrame(ts)
    risk = 1.5  # R = 1.5 ATR
    T["mfe_r"] = T.mfe / (T.r.abs() / T.ret.abs().replace(0, np.nan) * 0 + 1)  # placeholder, replaced below
    # mfe in R: mfe (fraction) / (1.5 * ATR / entry). r = ret / (risk/px) -> risk/px = ret / r
    rp = (T.ret / T.r).where(T.r != 0)
    T["mfe_r"] = T.mfe / rp
    print(f"\nside {side} filter {filt}: n={len(T)}  exits: {T.why.value_counts(normalize=True).round(2).to_dict()}")
    print("  P(MFE >= kR):", {k: round(float((T.mfe_r >= k).mean()), 3) for k in (0.5, 1, 2, 3, 5, 10)})
    print("  ret quantiles:", {q: round(float(T.ret.quantile(q)), 3) for q in (0.1, 0.25, 0.5, 0.75, 0.9, 0.97)})
    print("  hold quantiles:", {q: float(T.hold.quantile(q)) for q in (0.25, 0.5, 0.75, 0.9)})
    print("  stop distance (1.5 ATR / px) median:", round(float(rp.median()), 4), " by year win/avg:")
    T["y"] = pd.to_datetime(T.t).dt.year
    print(T.groupby("y").agg(n=("ret", "size"), win=("ret", lambda x: (x > 0).mean()), avg=("ret", "mean")).round(3).T.to_string())
