"""R8: one account following every live signal family with the app's sizing: risk_pct of equity per trade (scaled
by grade) over the stop or disaster-line distance, capped at max_pos_pct, and all open risk together at most heat_max.
Families: crypto trend A/B/C, crypto dips, US RSI(2) dips. Universes: the 20 streamed coins and 21 Pionex stocks
(today's names: survivorship flatters this), and the broad sets (58 coins incl. dead ones, 119 US names).
Usage: python research/r8_portfolio.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import NOW, vote  # noqa: E402
from r2_us import PIONEX, first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

D = Path(__file__).parent / "data"
CR = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
US = {k: f[f.index >= "2010-01-01"] for k, f in pd.read_pickle(D / "us.pkl").items() if len(f[f.index >= "2010-01-01"]) >= 400}
BTC = CR["BTC"].Close
BTC_UP = BTC > BTC.rolling(200).mean()
SPY = US["SPY"].Close
SPY_UP = SPY > SPY.rolling(200).mean()
PRIO = {"trendA": 0, "rsi2": 1, "cdip": 2, "trendB": 3, "rsi2C": 4, "trendC": 5}
SCALE = {"trendA": 1.0, "trendB": 0.5, "trendC": 0.5, "cdip": 0.5, "rsi2": 1.0, "rsi2C": 0.5}


def path(f, t):
    """Daily returns of one trade (side applied), rescaled so they compound to its realized net return."""
    c = f.Close.to_numpy(float)
    i, j = t["i"], t["j"]
    if j <= i:
        return pd.Series(dtype=float)
    r = t["side"] * (c[i + 1:j + 1] / c[i:j] - 1)
    gross = np.prod(1 + r)
    adj = ((1 + t["ret"]) / gross) ** (1 / len(r)) if gross > 0 and 1 + t["ret"] > 0 else 1.0
    return pd.Series((1 + r) * adj - 1, f.index[i + 1:j + 1])


def candidates(crypto: dict, us: dict) -> list:
    out = []
    for k, f in crypto.items():
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        v = vote(c)
        reg = BTC_UP.reindex(f.index).ffill().fillna(False)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        dd90 = c / c.rolling(90).max() - 1
        rs30 = c.pct_change(30) - BTC.pct_change(30).reindex(f.index)
        for side in (1, -1):
            ent = (v == side) & (v.shift(1) != side) & (reg if side > 0 else ~reg)
            ex = ((v < 1) if side > 0 else (v > -1)).to_numpy()
            for t in simulate(f, ent.to_numpy(), side, ex, an, sl=1.5, fee=0.0007, fund=0.10 / 365):
                i = t["i"]
                if side > 0:
                    n = int(vr.iloc[i] >= 1.0) + int(dd90.iloc[i] > -0.2)
                    fam = "trendA" if n == 2 else "trendB" if n == 1 else None
                else:
                    fam = "trendC" if rs30.iloc[i] <= 0 else None
                if fam:
                    out.append({**t, "mk": k, "fam": fam, "dist": 1.5 * an[i] / c.iloc[i], "f": f})
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & reg
        for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an, max_hold=10, fee=0.0007, fund=0.10 / 365):
            out.append({**t, "mk": k, "fam": "cdip", "dist": 3 * an[t["i"]] / c.iloc[t["i"]], "f": f})
    for k, f in us.items():
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & SPY_UP.reindex(f.index).ffill().fillna(False)
        drop = (c - c.shift(1)) / a.shift(1)
        for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), an, fee=0.0008, fund=0.05 / 365):
            out.append({**t, "mk": k, "fam": "rsi2C" if drop.iloc[t["i"]] < -2.5 else "rsi2", "dist": 3 * an[t["i"]] / c.iloc[t["i"]], "f": f})
    for t in out:
        t["entry_day"] = pd.Timestamp(t["f"].index[t["i"]]).normalize()
        t["is_us"] = t["fam"].startswith("rsi2")
    return out


def account(cands: list, risk_pct=2.0, max_pos=20.0, heat=6.0, start="2018-01-01"):
    """Daily book: entries at the signal close (US before crypto on the same date), marked at closes."""
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp(start)], key=lambda t: (t["entry_day"], not t["is_us"], PRIO[t["fam"]]))
    days = sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()} | {pd.Timestamp(start)})
    days = pd.DatetimeIndex(days)
    days = days[days >= pd.Timestamp(start)]
    eq, cash, open_, log, k = 1.0, 1.0, [], [], 0
    curve = []
    for d in days:
        # mark open positions, close the ones that end today
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            if d >= p["exit_day"]:
                cash += p["value"]
                log.append({"fam": p["fam"], "ret": p["value"] / p["cost"] - 1, "pnl": p["value"] - p["cost"], "day": d})
            else:
                still.append(p)
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        # new entries today
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]
            k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            used = sum(p["risk"] for p in open_) / eq * 100 if eq > 0 else 100
            take = min(risk_pct * SCALE[t["fam"]], heat - used)
            if take <= 0.1 * risk_pct * SCALE[t["fam"]]:
                log.append({"fam": t["fam"], "ret": np.nan, "pnl": 0.0, "day": d, "skipped": True})
                continue
            notional = min(eq * take / 100 / t["dist"], eq * max_pos / 100, cash)
            if notional <= 0:
                continue
            cash -= notional
            open_.append({"mk": t["mk"], "fam": t["fam"], "value": notional, "cost": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_), sum(p["value"] for p in open_)))
    C = pd.DataFrame(curve, columns=["day", "equity", "gross"]).set_index("day")
    L = pd.DataFrame(log)
    return C, L


def summary(C, L, label):
    r = C.equity.pct_change().dropna()
    yrs = (C.index[-1] - C.index[0]).days / 365.25
    m = C.equity.resample("ME").last().pct_change().dropna()
    done = L[~L.get("skipped", pd.Series(False, index=L.index)).fillna(False).astype(bool)] if len(L) else L
    by = done.groupby("fam").agg(n=("ret", "size"), win=("ret", lambda x: (x > 0).mean()), avg=("ret", "mean"), pnl=("pnl", "sum")) if len(done) else None
    out = {"label": label, "cagr": C.equity.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(365), "mdd": (C.equity / C.equity.cummax() - 1).min(),
           "worst_month": m.min(), "pos_months": (m > 0).mean(), "avg_gross": (C.gross / C.equity).mean(), "trades_per_yr": len(done) / yrs,
           "skipped": int(L.get("skipped", pd.Series(dtype=bool)).fillna(False).sum()) if len(L) else 0}
    return out, by


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    rows = []
    for label, crypto, us in (("串流 20 幣 + 21 美股", {k: v for k, v in CR.items() if k in NOW}, {k: v for k, v in US.items() if k in PIONEX}),
                              ("廣泛 58 幣 + 119 美股", CR, US)):
        cands = candidates(crypto, us)
        for rp, heat in ((2.0, 6.0), (1.0, 6.0), (2.0, 10.0)):
            C, L = account(cands, risk_pct=rp, heat=heat)
            s, by = summary(C, L, f"{label}・每筆 {rp}%・總風險 {heat}%")
            rows.append(s)
            if rp == 2.0 and heat == 6.0:
                print(f"\n{label}: by family (risk 2%, heat 6%)")
                print(by.round(4).to_string())
                yr = C.equity.resample("YE").last()
                print("yearly:", (yr / yr.shift(1).fillna(1.0) - 1).round(3).to_dict())
    print()
    print(pd.DataFrame(rows).round(4).to_string(index=False))
