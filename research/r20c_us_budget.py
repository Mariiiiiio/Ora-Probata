"""R20c: the US budget again, now honest: earnings gaps as one grade (r16b removed the look-ahead volume grade), and
RSI(2) dips graded by r20b's score (market dipped too, > 6% above the 200-day, 5-day drop >= 2.5 ATR). 1% risk per
trade, US heat 2%, RSI(2) at most half of it, earnings gaps first. Usage: python research/r20c_us_budget.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r20b_rsi2_grade as G  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
US = {k: f for k, f in G.new.items()}


def pead(us):
    out = []
    for t, e in E.items():
        f = us.get(t)
        if f is None:
            continue
        idx, a = f.index, atr(f)
        for ts in e.index:
            local = ts.tz_convert("America/New_York"); day = pd.Timestamp(local.date()); later = idx[idx > day]
            fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
            if fd is None:
                continue
            k = idx.get_loc(fd)
            if k < 60 or k + 16 >= len(idx):
                continue
            o = float(f.Open.iloc[k]); gap = o / f.Close.iloc[k - 1] - 1
            if not ((gap >= 0.07 and f.Close.iloc[k - 1] > f.Close.iloc[k - 60:k].mean()) or gap >= 0.10):
                continue
            sl, j, px = o - 2.5 * float(a.iloc[k - 1]), k + 14, float(f.Close.iloc[k + 14])
            for m in range(k, k + 15):
                if m > k and f.Open.iloc[m] <= sl: px, j = float(f.Open.iloc[m]), m; break
                if f.Low.iloc[m] <= sl: px, j = sl, m; break
            out.append({"i": k - 1, "j": j, "side": 1, "ret": px / o - 1 - 0.0016, "mk": t, "fam": "pead", "f": f,
                        "dist": 2.5 * float(a.iloc[k - 1]) / o, "entry_day": pd.Timestamp(idx[k - 1]).normalize()})
    return out


def account(cands, scale, heat=2.0, rsi_cap=0.5, risk=1.0, start="2013-06-01"):
    prio = {"pead": 0, "rsiA": 1, "rsiB": 2, "rsiC": 3}
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp(start) and scale.get(t["fam"], 0) > 0],
                   key=lambda t: (t["entry_day"], prio[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()} | {pd.Timestamp(start)}))
    cash, open_, k, curve, n, fam_n = 1.0, [], 0, [], 0, {}
    for d in days[days >= pd.Timestamp(start)]:
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            (still.append(p) if d < p["exit_day"] else None)
            if d >= p["exit_day"]:
                cash += p["value"]
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]; k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            used = sum(p["risk"] for p in open_) / eq * 100
            room = heat - used
            if t["fam"] != "pead":
                room = min(room, heat * rsi_cap - sum(p["risk"] for p in open_ if p["fam"] != "pead") / eq * 100)
            want = risk * scale[t["fam"]]
            take = min(want, room)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional; n += 1; fam_n[t["fam"]] = fam_n.get(t["fam"], 0) + 1
            open_.append({"mk": t["mk"], "fam": t["fam"], "value": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    C = pd.Series(dict(curve)); r = C.pct_change().dropna(); yrs = (C.index[-1] - C.index[0]).days / 365.25
    h1, h2 = r[r.index < "2020-01-01"], r[r.index >= "2020-01-01"]
    return {"cagr": C.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(252), "mdd": (C / C.cummax() - 1).min(),
            "sh_13_19": h1.mean() / h1.std() * np.sqrt(252), "sh_20_26": h2.mean() / h2.std() * np.sqrt(252), "n": n, **fam_n}


if __name__ == "__main__":
    rs = G.signals(US, "2005-01-01")
    for x in rs:
        x["fam"] = "rsiC" if x["news"] else "rsiA" if x["score"] >= 2 else "rsiB"
        x["entry_day"] = pd.Timestamp(x["f"].index[x["i"]]).normalize()
    pe = pead(US)
    print("earnings gaps", len(pe), "avg", round(float(np.mean([x["ret"] for x in pe])), 4), "| RSI(2)", len(rs))
    rows = []
    for nm, cands, sc, cap in (
            ("財報跳空 only", pe, {"pead": 1.0}, 0.5),
            ("+ RSI2 現行（全部，新聞半倉）", pe + rs, {"pead": 1.0, "rsiA": 1.0, "rsiB": 1.0, "rsiC": 0.5}, 0.5),
            ("+ RSI2 只做 2 分以上", pe + rs, {"pead": 1.0, "rsiA": 1.0}, 0.5),
            ("+ RSI2 2 分全倉、1 分半倉", pe + rs, {"pead": 1.0, "rsiA": 1.0, "rsiB": 0.5, "rsiC": 0.5}, 0.5),
            ("+ RSI2 2 分以上 + 新聞半倉", pe + rs, {"pead": 1.0, "rsiA": 1.0, "rsiC": 0.5}, 0.5),
            ("+ RSI2 只做 2 分以上（上限整個預算）", pe + rs, {"pead": 1.0, "rsiA": 1.0}, 1.0),
            ("RSI2 現行 only", rs, {"rsiA": 1.0, "rsiB": 1.0, "rsiC": 0.5}, 1.0),
            ("RSI2 2 分以上 only", rs, {"rsiA": 1.0}, 1.0)):
        rows.append({"variant": nm, **account(cands, sc, rsi_cap=cap)})
        print(rows[-1]["variant"], round(rows[-1]["sharpe"], 2), flush=True)
    pd.set_option("display.width", 220)
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    print("\nRSI2 only, 2005-2026:")
    for nm, sc in (("現行", {"rsiA": 1.0, "rsiB": 1.0, "rsiC": 0.5}), ("2 分以上", {"rsiA": 1.0})):
        print(nm, {k: round(v, 3) for k, v in account(rs, sc, rsi_cap=1.0, start="2005-06-01").items()})
