"""R8e: separate risk budgets per asset class. Crypto (trend A/B, dips) shares heat_crypto; US RSI(2) dips get their
own heat_us; trend shorts optionally with a tiny risk scale. Risk 1% per trade."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402
from r2_us import PIONEX  # noqa: E402

def account(cands, heat_cr=6.0, heat_us=2.0, risk=1.0, scale=None, start="2018-01-01"):
    scale = {**P8.SCALE, **(scale or {})}
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp(start) and scale.get(t["fam"], 0) > 0],
                   key=lambda t: (t["entry_day"], not t["is_us"], P8.PRIO[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()} | {pd.Timestamp(start)}))
    days = days[days >= pd.Timestamp(start)]
    cash, open_, k, curve, n = 1.0, [], 0, [], 0
    for d in days:
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            if d >= p["exit_day"]:
                cash += p["value"]
            else:
                still.append(p)
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]; k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            us = t["is_us"]
            used = sum(p["risk"] for p in open_ if p["us"] == us) / eq * 100
            want = risk * scale[t["fam"]]
            take = min(want, (heat_us if us else heat_cr) - used)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional; n += 1
            open_.append({"mk": t["mk"], "us": us, "value": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    C = pd.Series(dict(curve)); r = C.pct_change().dropna(); yrs = (C.index[-1] - C.index[0]).days / 365.25
    h1, h2 = r[r.index < "2022-01-01"], r[r.index >= "2022-01-01"]
    yr = C.resample("YE").last(); yr = yr / yr.shift(1).fillna(1.0) - 1
    return {"cagr": C.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(365), "mdd": (C / C.cummax() - 1).min(),
            "sh1": h1.mean() / h1.std() * np.sqrt(365), "sh2": h2.mean() / h2.std() * np.sqrt(365), "n": n, "y2022": yr.get(pd.Timestamp("2022-12-31")),
            "y2025": yr.get(pd.Timestamp("2025-12-31"))}

NO_US = {"rsi2": 0, "rsi2C": 0}
rows = []
for label, crypto, us in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}, {k: v for k, v in P8.US.items() if k in PIONEX}), ("廣泛", P8.CR, P8.US)):
    cands = P8.candidates(crypto, us)
    for nm, kw in (("加密 A+B+超跌（6%）", dict(scale={**NO_US, "trendC": 0})),
                   ("+ 美股超跌 獨立 2%", dict(scale={"trendC": 0}, heat_us=2.0)),
                   ("+ 美股超跌 獨立 4%", dict(scale={"trendC": 0}, heat_us=4.0)),
                   ("+ 做空 0.25 倍風險", dict(scale={**NO_US, "trendC": 0.25})),
                   ("加密 8% + 美股 2%", dict(scale={"trendC": 0}, heat_cr=8.0, heat_us=2.0))):
        rows.append({"universe": label, "variant": nm, **account(cands, **kw)})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
