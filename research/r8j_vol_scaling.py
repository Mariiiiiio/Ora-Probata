"""R8j: scale each crypto trade's risk by the market's volatility regime (portfolio-level vol targeting): risk x
clip(median / current, lo, hi) where current = BTC's 30-day realized vol at the entry and median = its trailing 1-year
median. Account as r8e (crypto heat 6%, 1% risk, trend A/B + dips), both universes, halves. The heat cap is scaled the
same way (a calmer market may carry more). Usage: python research/r8j_vol_scaling.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import NOW  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r8e_budgets as B  # noqa: E402

btc = P8.CR["BTC"].Close
vol = np.log(btc).diff().rolling(30).std()
ratio = (vol.rolling(365).median() / vol).dropna()


def account(cands, lo, hi, scale_heat):
    """r8e.account with each trade's risk (and optionally the heat cap) times the clipped vol ratio at its entry."""
    sc = {**P8.SCALE, "trendC": 0, "rsi2": 0, "rsi2C": 0}
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp("2018-01-01") and sc.get(t["fam"], 0) > 0],
                   key=lambda t: (t["entry_day"], P8.PRIO[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()}))
    cash, open_, k, curve = 1.0, [], 0, []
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
        x = ratio.asof(d)
        f_ = float(np.clip(x, lo, hi)) if np.isfinite(x) and (lo != hi or lo != 1.0) else 1.0  # before Feb 2018: no 1-year median yet
        heat = 6.0 * (f_ if scale_heat else 1.0)
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]; k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            used = sum(p["risk"] for p in open_) / eq * 100
            want = 1.0 * sc[t["fam"]] * f_
            take = min(want, heat - used)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional
            open_.append({"mk": t["mk"], "value": notional, "risk": notional * t["dist"], "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(),
                          "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    C = pd.Series(dict(curve)); r = C.pct_change().dropna(); yrs = (C.index[-1] - C.index[0]).days / 365.25
    h1, h2 = r[r.index < "2022-01-01"], r[r.index >= "2022-01-01"]
    return {"cagr": C.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(365), "mdd": (C / C.cummax() - 1).min(),
            "sh1": h1.mean() / h1.std() * np.sqrt(365), "sh2": h2.mean() / h2.std() * np.sqrt(365)}


rows = []
for label, crypto in (("串流 20 幣", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛 58 幣", P8.CR)):
    cs = P8.candidates(crypto, {})
    for nm, lo, hi, sh in (("固定風險（現行）", 1.0, 1.0, False), ("依波動 0.5–1.5 倍", 0.5, 1.5, False), ("依波動 0.5–1.0 倍（只減不加）", 0.5, 1.0, False),
                           ("依波動 0.5–1.5 倍＋總額度同步", 0.5, 1.5, True)):
        rows.append({"universe": label, "variant": nm, **account(cs, lo, hi, sh)})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
