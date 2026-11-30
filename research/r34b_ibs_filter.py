"""R34b: the RSI(2) dips whose signal close sat in the upper half of the day's range (IBS > 0.5: the bounce had already
started) earned about nothing in r34 in every period. Here: threshold sensitivity (0.4-0.8), the effect per unit of
risk (ATR), and the US budget (r20c: earnings gaps + graded dips, 2% heat, dips at most half) with those dips dropped
or at half risk. Live rule throughout: exit at the first close above the prior day's high.
Usage: python research/r34b_ibs_filter.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r20c_us_budget as B  # noqa: E402

D = Path(__file__).parent / "data"
COST, FUND = 0.0016, 0.10 / 365


def trades(data: dict, start: str) -> list:
    spy = data["SPY"].Close
    spy_up, spy_r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    out = []
    for t, f in data.items():
        if t == "SPY":
            continue
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & spy_up.reindex(c.index).ffill().fillna(False)
        drop = (c - c.shift(1)) / a.shift(1)
        above = c / c.rolling(200).mean() - 1
        r5a = (c / c.shift(5) - 1) / (a / c)
        sr2 = spy_r2.reindex(c.index).ffill()
        ibs = ((c - f.Low) / (f.High - f.Low).replace(0, np.nan)).to_numpy()
        ex = (c > f.High.shift(1)).to_numpy()
        for x in simulate(f, first(cond).to_numpy(), 1, ex, an, fee=COST / 2, fund=FUND):
            i = x["i"]
            if x["t"] < pd.Timestamp(start):
                continue
            score = int(sr2.iloc[i] < 30) + int(above.iloc[i] > 0.06) + int(r5a.iloc[i] <= -2.5)
            out.append({**x, "mk": t, "f": f, "score": score, "news": bool(drop.iloc[i] < -2.5), "ibs": float(ibs[i]),
                        "atrp": an[i] / c.iloc[i], "dist": 3 * an[i] / c.iloc[i], "entry_day": pd.Timestamp(f.index[i]).normalize()})
    return out


def tstat(x) -> float:
    x = np.asarray(x, float)
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 else 0.0


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    sets = {"design": (B.US, "2005-01-01"), "OOS 1995-04": (pd.read_pickle(D / "us_old.pkl"), "1995-01-01"),
            "Pionex-only": ({**pd.read_pickle(D / "us_pionex_long.pkl"), "SPY": B.US["SPY"]}, "2011-01-01")}
    allt = {}
    rows = []
    for nm, (data, start) in sets.items():
        T = [x for x in trades(data, start) if x["score"] >= 2 and not x["news"] and np.isfinite(x["ibs"])]
        allt[nm] = T
        df = pd.DataFrame([{k: v for k, v in x.items() if k != "f"} for x in T])
        if nm == "design":
            df["set"] = np.where(df.t < "2015-01-01", "design 2005-14", "design 2015-26")
        else:
            df["set"] = nm
        df["rn"] = df.ret / df.atrp
        for s, g in df.groupby("set"):
            for th in (0.4, 0.5, 0.6, 0.7, 0.8):
                hi, lo = g[g.ibs > th], g[g.ibs <= th]
                rows.append({"set": s, "th": th, "n_dropped": len(hi), "share": len(hi) / len(g), "drop_avg": hi.ret.mean(), "drop_t": tstat(hi.ret),
                             "keep_avg": lo.ret.mean(), "keep_t": tstat(lo.ret), "drop_rn": hi.rn.mean(), "keep_rn": lo.rn.mean(),
                             "all_avg": g.ret.mean()})
    print("graded RSI(2) dips (2-3 points, no news), split at IBS > th: the dropped trades vs the kept ones (net, per trade; rn = per ATR)")
    print(pd.DataFrame(rows).round(4).to_string(index=False))

    print("\nUS budget 2013-2026 (earnings gaps + graded dips; 1% risk, 2% heat, dips at most half), live exit:")
    rs = allt["design"]
    for x in rs:
        x["fam"] = "rsiA" if x["ibs"] <= 0.5 else "rsiB"
    pe = B.pead(B.US)
    out = []
    for nm, sc in (("now: every graded dip", {"pead": 1.0, "rsiA": 1.0, "rsiB": 1.0}),
                   ("IBS > 0.5 at half risk", {"pead": 1.0, "rsiA": 1.0, "rsiB": 0.5}),
                   ("IBS > 0.5 dropped", {"pead": 1.0, "rsiA": 1.0})):
        out.append({"variant": nm, **B.account(pe + rs, sc, rsi_cap=0.5)})
    print(pd.DataFrame(out).round(3).to_string(index=False))
    print("\ndips alone 2005-2026, whole budget:")
    out = []
    for nm, sc in (("now", {"rsiA": 1.0, "rsiB": 1.0}), ("IBS > 0.5 half", {"rsiA": 1.0, "rsiB": 0.5}), ("IBS > 0.5 dropped", {"rsiA": 1.0})):
        out.append({"variant": nm, **B.account(rs, sc, rsi_cap=1.0, start="2005-06-01")})
    print(pd.DataFrame(out).round(3).to_string(index=False))
