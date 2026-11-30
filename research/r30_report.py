"""R30: the performance report under the rules as they run now. Per signal: trades, win rate, average, median, average
win / loss, payoff, profit factor, best / worst, holding days, for the full research period and since 2022. Then one
account following everything (crypto heat 6%, US heat 2% with RSI(2) capped at half, 20% max position, cash-limited)
at 1% and 2% risk per trade: CAGR, Sharpe, drawdown, months, each year.
Rules: trend A/B longs (BTC regime, btcweak; 1.5 ATR stop; out below any average); crypto dips (A at the close, B by a
limit 0.5 ATR under it for 3 days; 5 ATR insurance stop; out above the 5-day or 10 days); US RSI(2) A (2-3 points, no
news; 5 ATR insurance stop; out above the prior day's high or 20 days); earnings gaps (open, 2.5 ATR stop, 15 sessions).
Usage: python research/r30_report.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
from r1_crypto import vote  # noqa: E402
from r2_us import FEE, FUND, first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402
    import r20c_us_budget as C20  # noqa: E402

D = Path(__file__).parent / "data"
CR = P8.CR  # 58 coins incl. delisted, 2017-
BTC = CR["BTC"].Close
UP, BV, BR2 = BTC > BTC.rolling(200).mean(), vote(BTC), rsi(BTC, 2)


def crypto_trades():
    out = []
    for k, f in CR.items():
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        v = vote(c)
        reg = UP.reindex(f.index).ffill().fillna(False)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        dd90 = c / c.rolling(90).max() - 1
        gn = (vr >= 1).astype(int) + (dd90 > -0.2).astype(int)
        weak = (BV.reindex(f.index).ffill() < 0) & (k != "BTC")
        ent = (v == 1) & (v.shift(1) != 1) & reg & (gn >= 1) & ~((gn == 1) & weak)
        for t in simulate(f, ent.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365):
            g = "A" if gn.iloc[t["i"]] == 2 else "B"
            out.append({**t, "mk": k, "f": f, "fam": f"trend{g}", "key": f"趨勢做多 {g}", "dist": 1.5 * an[t["i"]] / c.iloc[t["i"]]})
        sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (BR2.reindex(f.index).ffill() < 10).astype(int)
        cond = first((c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & reg)
        ex = (c > c.rolling(5).mean()).to_numpy()
        for g, mask, lim in (("A", sc >= 2, None), ("B", sc == 1, 0.5)):
            for t in simulate(f, (cond & mask).to_numpy(), 1, ex, an, sl=5.0, max_hold=10, fee=0.0007, fund=0.10 / 365, lim=lim, lim_days=3):
                if t["why"] == "nofill":
                    out.append({"fam": f"cdip{g}", "key": f"加密超跌 {g}", "nofill": True, "t": t["t"]})
                    continue
                out.append({**t, "mk": k, "f": f, "fam": f"cdip{g}", "key": f"加密超跌 {g}", "dist": 3 * an[t["i"]] / c.iloc[t["i"]]})
    return out


def us_trades():
    out = []
    spy = G.new["SPY"].Close
    up, r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    for k, f in G.new.items():
        if k == "SPY":
            continue
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(c.index).ffill().fillna(False)
        score = ((r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
                 + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
        news = (c - c.shift(1)) / a.shift(1) < -2.5
        ex = np.r_[False, c.to_numpy()[1:] > f.High.to_numpy()[:-1]]
        for t in simulate(f, (first(cond) & (score >= 2) & ~news).to_numpy(), 1, ex, an, sl=5.0, max_hold=20, fee=FEE, fund=0.10 / 365):
            out.append({**t, "mk": k, "f": f, "fam": "rsiA", "key": "美股超賣 A", "dist": 3 * an[t["i"]] / c.iloc[t["i"]]})
    for x in C20.pead(C20.US):
        out.append({**x, "key": "財報跳空", "t": pd.Timestamp(x["f"].index[x["i"] + 1]), "hold": x["j"] - x["i"]})
    return out


def table(trades):
    rows = []
    for key in ("趨勢做多 A", "趨勢做多 B", "加密超跌 A", "加密超跌 B", "美股超賣 A", "財報跳空"):
        allt = [x for x in trades if x["key"] == key]
        nofill = sum(1 for x in allt if x.get("nofill"))
        for per, lo in (("全期", "1900"), ("2022 年後", "2022-01-01")):
            r = np.array([x["ret"] for x in allt if not x.get("nofill") and pd.Timestamp(x["t"]) >= pd.Timestamp(lo)])
            if not len(r):
                continue
            w, l_ = r[r > 0], r[r <= 0]
            rows.append({"訊號": key, "期間": per, "筆數": len(r), "勝率": (r > 0).mean(), "平均": r.mean(), "中位數": np.median(r),
                         "平均賺": w.mean() if len(w) else np.nan, "平均賠": l_.mean() if len(l_) else np.nan,
                         "盈虧比": (w.mean() / -l_.mean()) if len(w) and len(l_) else np.nan, "獲利因子": w.sum() / -l_.sum() if len(l_) else np.nan,
                         "最好": r.max(), "最差": r.min(),
                         "持有天數": float(np.median([x["hold"] for x in allt if not x.get("nofill") and pd.Timestamp(x["t"]) >= pd.Timestamp(lo)])),
                         "限價成交率": (1 - nofill / (nofill + sum(1 for x in allt if not x.get("nofill")))) if nofill else np.nan})
    return pd.DataFrame(rows)


def account(cands, risk, start="2018-01-01"):
    prio = {"trendA": 0, "rsiA": 1, "pead": 0.5, "cdipA": 2, "trendB": 3, "cdipB": 4}
    scale = {"trendA": 1.0, "trendB": 0.5, "cdipA": 1.0, "cdipB": 0.5, "rsiA": 1.0, "pead": 1.0}
    cands = sorted([t for t in cands if not t.get("nofill") and pd.Timestamp(t["f"].index[t["i"]]) >= pd.Timestamp(start)],
                   key=lambda t: (pd.Timestamp(t["f"].index[t["i"]]).normalize(), prio[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d.normalize() for t in cands for d in t["f"].index[t["i"]:t["j"] + 1]}))
    cash, open_, k, curve = 1.0, [], 0, []
    for d in days:
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            (cash := cash + p["value"]) if d >= p["exit_day"] else still.append(p)
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and pd.Timestamp(cands[k]["f"].index[cands[k]["i"]]).normalize() <= d:
            t = cands[k]; k += 1
            if pd.Timestamp(t["f"].index[t["i"]]).normalize() < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            us = t["fam"] in ("rsiA", "pead")
            used = sum(p["risk"] for p in open_ if p["us"] == us) / eq * 100
            room = (2.0 if us else 6.0) - used
            if t["fam"] == "rsiA":
                room = min(room, 1.0 - sum(p["risk"] for p in open_ if p["fam"] == "rsiA") / eq * 100)
            want = risk * scale[t["fam"]]
            take = min(want, room)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional
            open_.append({"mk": t["mk"], "fam": t["fam"], "us": us, "value": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    return pd.Series(dict(curve))


def stats(C):
    r = C.pct_change().dropna()
    yrs = (C.index[-1] - C.index[0]).days / 365.25
    m = C.resample("ME").last().pct_change().dropna()
    y = C.resample("YE").last()
    y = (y / y.shift(1).fillna(C.iloc[0]) - 1)
    return {"年化": C.iloc[-1] ** (1 / yrs) - 1, "夏普": r.mean() / r.std() * np.sqrt(365), "最大回撤": (C / C.cummax() - 1).min(),
            "最差月": m.min(), "賺錢月份": (m > 0).mean(), **{str(k.year): v for k, v in y.items()}}


if __name__ == "__main__":
    ct, ut = crypto_trades(), us_trades()
    pd.set_option("display.width", 250)
    T = table(ct + ut)
    print(T.round(4).to_string(index=False))
    T.to_pickle(D / "r30_table.pkl")
    rows = []
    for risk in (1.0, 2.0):
        for nm, cs in (("加密（趨勢 + 超跌）", ct), ("美股（超賣 + 財報）", ut), ("全部一起", ct + ut)):
            start = "2018-01-01" if nm != "美股（超賣 + 財報）" else "2013-06-01"
            rows.append({"組合": nm, "每筆風險": f"{risk:.0f}%", **stats(account([x for x in cs if "f" in x], risk, start))})
    A = pd.DataFrame(rows)
    A.to_pickle(D / "r30_account.pkl")
    print(A.round(3).to_string(index=False))
