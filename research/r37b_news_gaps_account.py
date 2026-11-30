"""R37b: the non-earnings ("news") gap-ups of r37 under the live earnings-gap rule (>= 10%, or 7% while above the 60-day
average; bought at the open, 2.5 ATR stop, 15 sessions): per trade with month-clustered t (gaps cluster in news-heavy
months), and in the US budget of r20c (2013-2026, 1% risk, 2% heat, RSI(2) dips at most half): earnings gaps + graded
dips as today, then + news gaps (after the earnings gaps in priority), at full or half risk. Usage:
python research/r37b_news_gaps_account.py"""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r37_news_gaps as N  # noqa: E402
from sim import atr  # noqa: E402

with contextlib.redirect_stdout(io.StringIO()):
    import r20b_rsi2_grade as G  # noqa: E402
    import r20c_us_budget as B  # noqa: E402

D = Path(__file__).parent / "data"


def news_cands(data: dict, E: dict, start: str) -> list:
    """r37's news gap-ups under the live rule, as account candidates (r20c's conventions: i = the session before the
    gap, the path rescaled to the realized return)."""
    out = []
    for t in N.trades(data, E, start, "x"):
        if t["kind"] != "news" or t["side"] < 0 or not (t["gap"] >= 0.10 or (t["gap"] >= 0.07 and t["up60"])):
            continue
        f = data[t["sym"]]
        f = f[f.index >= start]
        k = f.index.get_loc(t["t"])
        j = min(k + N.DAYS - 1, len(f) - 1)
        if t["why"] == "stop":  # the stop day: the first session whose low reached it
            a = atr(f).to_numpy()
            stop = f.Open.iloc[k] - N.STOP * a[k - 1]
            j = next(m for m in range(k, k + N.DAYS) if f.Low.iloc[m] <= stop or (m > k and f.Open.iloc[m] <= stop))
        out.append({"i": k - 1, "j": j, "side": 1, "ret": t["ret"], "mk": t["sym"], "fam": "news", "f": f,
                    "dist": N.STOP * float(atr(f).iloc[k - 1]) / float(f.Open.iloc[k]), "entry_day": pd.Timestamp(f.index[k - 1]).normalize(),
                    "t": t["t"], "excess": t["excess"]})
    return out


def account(cands, scale, heat=2.0, rsi_cap=0.5, risk=1.0, start="2013-06-01"):
    """r20c.account with one more family: news gaps share the US heat with the earnings gaps (not the RSI(2) cap)."""
    prio = {"pead": 0, "news": 1, "rsiA": 2}
    cands = sorted([t for t in cands if t["entry_day"] >= pd.Timestamp(start) and scale.get(t["fam"], 0) > 0],
                   key=lambda t: (t["entry_day"], prio[t["fam"]]))
    days = pd.DatetimeIndex(sorted({d for t in cands for d in t["f"].index[t["i"]:t["j"] + 1].normalize()} | {pd.Timestamp(start)}))
    cash, open_, k, curve, fam_n = 1.0, [], 0, [], {}
    for d in days[days >= pd.Timestamp(start)]:
        still = []
        for p in open_:
            r = p["path"].get(d)
            if r is not None and np.isfinite(r):
                p["value"] *= 1 + r
            if d < p["exit_day"]:
                still.append(p)
            else:
                cash += p["value"]
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and cands[k]["entry_day"] <= d:
            t = cands[k]; k += 1
            if t["entry_day"] < d or any(p["mk"] == t["mk"] for p in open_):
                continue
            room = heat - sum(p["risk"] for p in open_) / eq * 100
            if t["fam"].startswith("rsi"):
                room = min(room, heat * rsi_cap - sum(p["risk"] for p in open_ if p["fam"].startswith("rsi")) / eq * 100)
            want = risk * scale[t["fam"]]
            take = min(want, room)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / t["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional
            fam_n[t["fam"]] = fam_n.get(t["fam"], 0) + 1
            open_.append({"mk": t["mk"], "fam": t["fam"], "value": notional, "risk": notional * t["dist"],
                          "exit_day": pd.Timestamp(t["f"].index[t["j"]]).normalize(), "path": P8.path(t["f"], t).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    C = pd.Series(dict(curve)); r = C.pct_change().dropna(); yrs = (C.index[-1] - C.index[0]).days / 365.25
    h1, h2 = r[r.index < "2020-01-01"], r[r.index >= "2020-01-01"]
    return {"cagr": C.iloc[-1] ** (1 / yrs) - 1, "sharpe": r.mean() / r.std() * np.sqrt(252), "mdd": (C / C.cummax() - 1).min(),
            "sh_13_19": h1.mean() / h1.std() * np.sqrt(252), "sh_20_26": h2.mean() / h2.std() * np.sqrt(252), **fam_n}


if __name__ == "__main__":
    pd.set_option("display.width", 220)
    US = B.US
    news = news_cands(US, pd.read_pickle(D / "earnings.pkl"), "2013-06-01")
    X = pd.DataFrame([{"t": x["t"], "ret": x["ret"], "excess": x["excess"]} for x in news])
    X["month"] = X.t.dt.to_period("M")
    m = X.groupby("month")[["ret", "excess"]].mean()
    tc = lambda s: s.mean() / (s.std(ddof=1) / np.sqrt(len(s)))
    print(f"news gap-ups (design set, live rule): {len(X)} trades in {len(m)} months | per trade {X.ret.mean():+.4f} | "
          f"month-clustered t {tc(m.ret):.2f} (excess over drift {X.excess.mean():+.4f}, clustered t {tc(m.excess):.2f})")
    PLn = pd.read_pickle(D / "us_pionex_long.pkl")
    Xp = pd.DataFrame([{"t": x["t"], "ret": x["ret"], "excess": x["excess"]} for x in news_cands(PLn, pd.read_pickle(D / "earnings_pionex.pkl"), "2013-06-01")])
    mp = Xp.groupby(Xp.t.dt.to_period("M"))[["ret", "excess"]].mean()
    print(f"news gap-ups (Pionex-only names): {len(Xp)} trades in {len(mp)} months | per trade {Xp.ret.mean():+.4f} | month-clustered t {tc(mp.ret):.2f} "
          f"(excess {Xp.excess.mean():+.4f}, clustered t {tc(mp.excess):.2f})")

    rs = [x for x in G.signals(US, "2005-01-01") if x["score"] >= 2 and not x["news"]]
    for x in rs:
        x["fam"], x["entry_day"] = "rsiA", pd.Timestamp(x["f"].index[x["i"]]).normalize()
    pe = B.pead(US)
    rows = []
    for nm, sc in (("today: earnings gaps + graded dips", {"pead": 1.0, "rsiA": 1.0}),
                   ("+ news gaps, full risk", {"pead": 1.0, "news": 1.0, "rsiA": 1.0}),
                   ("+ news gaps, half risk", {"pead": 1.0, "news": 0.5, "rsiA": 1.0}),
                   ("earnings + news gaps only", {"pead": 1.0, "news": 1.0}),
                   ("earnings gaps only", {"pead": 1.0})):
        rows.append({"variant": nm, **account(pe + news + rs, sc)})
        print(nm, round(rows[-1]["sharpe"], 3), flush=True)
    print(pd.DataFrame(rows).round(3).to_string(index=False))
    rows = []
    for heat in (2.0, 3.0, 4.0):
        for nm, sc in (("today", {"pead": 1.0, "rsiA": 1.0}), ("+ news full", {"pead": 1.0, "news": 1.0, "rsiA": 1.0})):
            rows.append({"heat": heat, "variant": nm, **account(pe + news + rs, sc, heat=heat)})
    print("\nby US heat budget:")
    print(pd.DataFrame(rows).round(3).to_string(index=False))
