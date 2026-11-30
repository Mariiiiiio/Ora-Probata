"""R8c: how should the risk budget be shared? Variants of the account in R8: risk per trade, a heat reserve that keeps
room for grade-A trend trades, and dropping families. Both universes, 2018-2026."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402
from r2_us import PIONEX  # noqa: E402

def account(cands, risk_pct=1.0, max_pos=20.0, heat=6.0, reserve=0.0, drop=(), start="2018-01-01"):
    """R8's account with a reserve: families other than trendA may only use heat up to heat - reserve."""
    cands = [t for t in cands if t["fam"] not in drop]
    orig = P8.account.__wrapped__ if hasattr(P8.account, "__wrapped__") else None
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp(start)], key=lambda t: (t["entry_day"], not t["is_us"], P8.PRIO[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()} | {pd.Timestamp(start)}))
    days = days[days >= pd.Timestamp(start)]
    cash, open_, log, k, curve = 1.0, [], [], 0, []
    for d in days:
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            if d >= p["exit_day"]:
                cash += p["value"]
                log.append({"fam": p["fam"], "ret": p["value"] / p["cost"] - 1})
            else:
                still.append(p)
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]; k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            used = sum(p["risk"] for p in open_) / eq * 100
            cap = heat if t["fam"] == "trendA" else heat - reserve
            want = risk_pct * P8.SCALE[t["fam"]]
            take = min(want, cap - used)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * max_pos / 100, cash)
            if notional <= 0:
                continue
            cash -= notional
            open_.append({"mk": t["mk"], "fam": t["fam"], "value": notional, "cost": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    C = pd.Series(dict(curve))
    r = C.pct_change().dropna()
    yrs = (C.index[-1] - C.index[0]).days / 365.25
    L = pd.DataFrame(log)
    h1, h2 = r[r.index < "2022-01-01"], r[r.index >= "2022-01-01"]
    return {"cagr": C.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(365), "mdd": (C / C.cummax() - 1).min(),
            "sh1": h1.mean() / h1.std() * np.sqrt(365), "sh2": h2.mean() / h2.std() * np.sqrt(365), "n": len(L),
            "worst_m": C.resample("ME").last().pct_change().min()}

rows = []
for label, crypto, us in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}, {k: v for k, v in P8.US.items() if k in PIONEX}), ("廣泛", P8.CR, P8.US)):
    cands = P8.candidates(crypto, us)
    for nm, kw in (("2% / 6%", dict(risk_pct=2.0)), ("1% / 6%", dict(risk_pct=1.0)), ("1% / 6% 保留 2% 給 A", dict(risk_pct=1.0, reserve=2.0)),
                   ("1% / 6% 保留 3% 給 A", dict(risk_pct=1.0, reserve=3.0)), ("1% / 6% 不做超跌", dict(risk_pct=1.0, drop=("cdip", "rsi2", "rsi2C"))),
                   ("1% / 6% 不做空", dict(risk_pct=1.0, drop=("trendC",))), ("1% / 6% 只做趨勢 A", dict(risk_pct=1.0, drop=("trendB", "trendC", "cdip", "rsi2", "rsi2C"))),
                   ("1% / 10%", dict(risk_pct=1.0, heat=10.0)), ("0.5% / 6%", dict(risk_pct=0.5))):
        rows.append({"universe": label, "variant": nm, **account(cands, **kw)})
        print(rows[-1]["universe"], nm, round(rows[-1]["sharpe"], 3), flush=True)
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
