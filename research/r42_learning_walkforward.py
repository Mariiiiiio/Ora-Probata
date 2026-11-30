"""R42: the learning rules (learn.py) on history, before they act on the live book.

Walk-forward: research trades of every live kind (r30's rules) and of the filters' rejects, entered from 2024-11-01 on,
are replayed in time order through learn.Learner. Each trade gets the state its kind (or filter) was in when it was
entered: full, half, paused (followed in the shadow book, weight 0) or promoted (a reject opened at half risk).
Expectations come only from trades entered 2022-01-01 to 2024-10-31, so the window never sees its own future.
Accounts with r30's sizing (1% risk, crypto heat 6%, US heat 2%, RSI(2) at most half): never adjust, version 0 (half
while below the band, the radar's old rule), version 1 (pause and promote too).
Placebo: every window trade's return redrawn from its own pre-window distribution (nothing changed), N times; the rules
should rarely act. Decision written before the run: version 1 ships only if its account is not worse than never
adjusting (paired daily difference) and the placebo pauses or promotes in at most 5% of kind-runs.
Usage: python research/r42_learning_walkforward.py [n_placebo=200]"""
import contextlib
import io
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
with contextlib.redirect_stdout(io.StringIO()):
    import r30_report as R30  # noqa: E402
from ora_probata import learn  # noqa: E402
import r8_portfolio as P8  # noqa: E402
from r1_crypto import vote  # noqa: E402
from r2_us import FEE, first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402

PRE, W0 = pd.Timestamp("2022-01-01"), pd.Timestamp("2024-11-01")
KEY = {"trendA": "trendA", "trendB": "trendB", "cdipA": "cdipA", "cdipB": "cdipB", "rsiA": "rsi2", "pead": "pead"}
VERSUS = {"nograde": "trendB", "regime": "trendB", "btcweak": "trendB", "dipweak": "cdipB", "btcdown": "cdipB",
          "rsiweak": "rsi2", "news": "rsi2", "spydown": "rsi2", "pead_weak": "pead"}
FAM = {"trendA": "trendA", "trendB": "trendB", "cdipA": "cdipA", "cdipB": "cdipB", "rsi2": "rsiA", "pead": "pead"}  # key -> r30 budget family
SCALE = {"trendA": 1.0, "trendB": 0.5, "cdipA": 1.0, "cdipB": 0.5, "rsiA": 1.0, "pead": 1.0}


def crypto_all() -> list:
    """r30's crypto rules, plus the signals its filters turn down (each a separate mask on the same day's vote)."""
    out = []
    for k, f in R30.CR.items():
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        v = vote(c)
        reg = R30.UP.reindex(f.index).ffill().fillna(False).astype(bool)
        vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
        dd90 = c / c.rolling(90).max() - 1
        gn = (vr >= 1).astype(int) + (dd90 > -0.2).astype(int)
        weak = (R30.BV.reindex(f.index).ffill() < 0) & (k != "BTC")
        sig = (v == 1) & (v.shift(1) != 1)
        for why, m in ((None, sig & reg & (gn >= 1) & ~((gn == 1) & weak)), ("nograde", sig & reg & (gn == 0)),
                       ("btcweak", sig & reg & (gn == 1) & weak), ("regime", sig & ~reg & (gn >= 1))):
            for t in simulate(f, m.to_numpy(), 1, (v < 1).to_numpy(), an, sl=1.5, fee=0.0007, fund=0.10 / 365):
                fam = "trendB" if why else f"trend{'A' if gn.iloc[t['i']] == 2 else 'B'}"
                out.append({**t, "mk": k, "f": f, "fam": fam, "why": why, "dist": 1.5 * an[t["i"]] / c.iloc[t["i"]]})
        sc = (vr < 0.8).astype(int) + (c / c.rolling(200).mean() - 1 > 0.3).astype(int) + (R30.BR2.reindex(f.index).ffill() < 10).astype(int)
        dip = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5)
        cond = first(dip & reg)
        ex = (c > c.rolling(5).mean()).to_numpy()
        for why, fam, m, lim in ((None, "cdipA", cond & (sc >= 2), None), (None, "cdipB", cond & (sc == 1), 0.5),
                                 ("dipweak", "cdipB", cond & (sc == 0), None), ("btcdown", "cdipB", first(dip & ~reg), None)):
            for t in simulate(f, m.to_numpy(), 1, ex, an, sl=5.0, max_hold=10, fee=0.0007, fund=0.10 / 365, lim=lim, lim_days=3):
                if t["why"] == "nofill":
                    continue
                out.append({**t, "mk": k, "f": f, "fam": fam, "why": why, "dist": 3 * an[t["i"]] / c.iloc[t["i"]]})
    return out


def us_all() -> list:
    """r30's US RSI(2) rule and earnings gaps, plus the dips and gaps their filters turn down."""
    out = []
    spy = R30.G.new["SPY"].Close
    up, r2 = spy > spy.rolling(200).mean(), rsi(spy, 2)
    for k, f in R30.G.new.items():
        if k == "SPY":
            continue
        c, a = f.Close, atr(f)
        an = a.to_numpy()
        upk = up.reindex(c.index).ffill().fillna(False).astype(bool)
        base = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5)
        score = ((r2.reindex(c.index).ffill() < 30).astype(int) + (c / c.rolling(200).mean() - 1 > 0.06).astype(int)
                 + ((c / c.shift(5) - 1) / (a / c) <= -2.5).astype(int))
        news = (c - c.shift(1)) / a.shift(1) < -2.5
        ex = np.r_[False, c.to_numpy()[1:] > f.High.to_numpy()[:-1]]
        go = first(base & upk)
        for why, m in ((None, go & (score >= 2) & ~news), ("rsiweak", go & (score < 2) & ~news), ("news", go & news),
                       ("spydown", first(base & ~upk))):
            for t in simulate(f, m.to_numpy(), 1, ex, an, sl=5.0, max_hold=20, fee=FEE, fund=0.10 / 365):
                out.append({**t, "mk": k, "f": f, "fam": "rsiA", "why": why, "dist": 3 * an[t["i"]] / c.iloc[t["i"]]})
    for x in R30.C20.pead(R30.C20.US):
        out.append({**x, "why": None})
    for x in pead_weak(R30.C20.US):
        out.append({**x, "why": "pead_weak"})
    return out


def pead_weak(us: dict) -> list:
    """Earnings gaps the live rule turns down: up 7% to 10% at the open while the prior close was under its 60-day average."""
    out = []
    for t, e in R30.C20.E.items():
        f = us.get(t)
        if f is None:
            continue
        idx, a = f.index, atr(f)
        for ts in e.index:
            local = ts.tz_convert("America/New_York")
            day = pd.Timestamp(local.date())
            later = idx[idx > day]
            fd = (later[0] if len(later) else None) if local.hour >= 16 else (day if day in idx else (later[0] if len(later) else None))
            if fd is None:
                continue
            k = idx.get_loc(fd)
            if k < 60 or k + 16 >= len(idx):
                continue
            o = float(f.Open.iloc[k])
            gap = o / f.Close.iloc[k - 1] - 1
            if not (0.07 <= gap < 0.10 and f.Close.iloc[k - 1] <= f.Close.iloc[k - 60:k].mean()):
                continue
            sl, j, px = o - 2.5 * float(a.iloc[k - 1]), k + 14, float(f.Close.iloc[k + 14])
            for m in range(k, k + 15):
                if m > k and f.Open.iloc[m] <= sl:
                    px, j = float(f.Open.iloc[m]), m
                    break
                if f.Low.iloc[m] <= sl:
                    px, j = sl, m
                    break
            out.append({"i": k - 1, "j": j, "side": 1, "ret": px / o - 1 - 0.0016, "mk": t, "fam": "pead", "f": f,
                        "dist": 2.5 * float(a.iloc[k - 1]) / o})
    return out


def prepare(raw: list) -> list:
    rows = []
    for t in raw:
        f = t["f"]
        if t["j"] <= t["i"]:
            continue
        key = KEY[t["fam"]] if not t["why"] else VERSUS[t["why"]]
        rows.append({**t, "key": key, "t_in": pd.Timestamp(f.index[t["i"]]), "t_out": pd.Timestamp(f.index[t["j"]]),
                     "pct": min(0.01 * SCALE[t["fam"]] / t["dist"], 0.2) if t["dist"] > 0 else 0.0})
    return rows


def expectations(rows: list) -> tuple:
    ex, pool = {}, defaultdict(list)
    for r in rows:
        if PRE <= r["t_in"] < W0:
            pool[r["why"] or r["key"]].append(r["ret"])
    for k in set(KEY.values()):
        xs = np.array(pool[k])
        ex[k] = (float(xs.mean()), float(xs.std(ddof=1)))
    return ex, {k: np.array(v) for k, v in pool.items()}


def walk(rows: list, ex: dict, rules, rets=None) -> tuple:
    """Replay the window: at each entry the state decides the weight, at each exit the trade joins the learner. Exits
    come before entries on the same day. Returns (weights by row index, learner snapshot)."""
    lr = learn.Learner(ex, VERSUS, rules) if rules is not None else None
    ev = []
    for i, r in enumerate(rows):
        ev.append((r["t_in"], 1, i))
        ev.append((r["t_out"], 0, i))
    ev.sort(key=lambda x: (x[0], x[1]))
    w, role = {}, {}
    for t, kind, i in ev:
        r = rows[i]
        ret = r["ret"] if rets is None else rets[i]
        if kind == 1:
            if lr is None:
                w[i], role[i] = (0.0, r["why"]) if r["why"] else (1.0, None)
            elif r["why"]:
                on = lr.filters[r["why"]]["on"]
                w[i], role[i] = (0.5, "promoted") if on else (0.0, r["why"])
            else:
                s = lr.kinds[r["key"]]["state"]
                w[i], role[i] = learn.WEIGHT[s], (learn.PAUSED if s == "paused" else None)
        elif lr is not None:
            ro = role[i]
            lr.add(learn.Trade(r["key"], ret, t.to_pydatetime(), reason=None if ro in (None, "promoted") else ro,
                               promoted=r["why"] if ro == "promoted" else None, pct=r["pct"] * max(w[i], 0.5)))
    return w, (lr.snapshot() if lr else None)


def account_w(rows: list, w: dict, risk: float = 1.0) -> pd.Series:
    """r30's account (heat caps, 20% position cap, cash-limited, one position per market), each trade's risk times its
    weight; weight 0 is not traded."""
    prio = {"trendA": 0, "rsiA": 1, "pead": 0.5, "cdipA": 2, "trendB": 3, "cdipB": 4}
    cands = sorted([(i, r) for i, r in enumerate(rows) if w.get(i, 0) > 0], key=lambda x: (x[1]["t_in"].normalize(), prio[x[1]["fam"]]))
    days = pd.DatetimeIndex(sorted({d.normalize() for _, r in cands for d in r["f"].index[r["i"]:r["j"] + 1]}))
    cash, open_, k, curve = 1.0, [], 0, []
    for d in days:
        still = []
        for p in open_:
            x = p["path"].get(d)
            if x is not None and np.isfinite(x):
                p["value"] *= 1 + x
            (cash := cash + p["value"]) if d >= p["exit_day"] else still.append(p)
        open_ = still
        eq = cash + sum(p["value"] for p in open_)
        while k < len(cands) and cands[k][1]["t_in"].normalize() <= d:
            i, r = cands[k]
            k += 1
            if r["t_in"].normalize() < d or any(p["mk"] == r["mk"] for p in open_):
                continue
            us = r["fam"] in ("rsiA", "pead")
            used = sum(p["risk"] for p in open_ if p["us"] == us) / eq * 100
            room = (2.0 if us else 6.0) - used
            if r["fam"] == "rsiA":
                room = min(room, 1.0 - sum(p["risk"] for p in open_ if p["fam"] == "rsiA") / eq * 100)
            want = risk * SCALE[r["fam"]] * w[i]
            take = min(want, room)
            if take <= 0.1 * want:
                continue
            notional = min(eq * take / 100 / r["dist"], eq * 0.2, cash)
            if notional <= 0:
                continue
            cash -= notional
            open_.append({"mk": r["mk"], "fam": r["fam"], "us": us, "value": notional, "risk": notional * r["dist"],
                          "exit_day": r["t_out"].normalize(), "path": P8.path(r["f"], r).rename(lambda x: pd.Timestamp(x).normalize())})
        curve.append((d, cash + sum(p["value"] for p in open_)))
    return pd.Series(dict(curve))


def placebo(rows: list, ex: dict, pool: dict, n: int, rules) -> dict:
    """Window returns redrawn from each key's (or filter's) own pre-window returns: the edge did not change, so any
    pause, promotion or long halving is a false alarm."""
    rng = random.Random(7)  # not the calibration's seed: the bars are checked on draws they were not fitted to
    acts = defaultdict(int)
    names = sorted({r["why"] or r["key"] for r in rows})
    half_share = defaultdict(list)
    for _ in range(n):
        rets = [float(rng.choice(pool[r["why"] or r["key"]])) for r in rows]
        w, snap = walk(rows, ex, rules, rets)
        for e in snap["events"]:
            acts[(e["name"], e["rule"])] += 1
        seen = {(e["name"], e["rule"]) for e in snap["events"]}
        for nm in names:
            for rule in ("half", "pause", "promote"):
                acts[(nm, rule, "runs")] += (nm, rule) in seen
        for k in set(KEY.values()):
            ws = [w[i] for i, r in enumerate(rows) if not r["why"] and r["key"] == k]
            if ws:
                half_share[k].append(sum(x < 1 for x in ws) / len(ws))
    return {"acts": acts, "half_share": {k: float(np.mean(v)) for k, v in half_share.items()}, "n": n, "names": names}


def month_blocks(rows: list, key: str, end=W0) -> list:
    """A kind's record from 2022 to `end` as calendar months of returns, by close month, empty months included."""
    by = {m: [] for m in pd.period_range(PRE, end - pd.Timedelta(days=1), freq="M")}
    for r in rows:
        if not r["why"] and r["key"] == key and PRE <= r["t_in"] < end:
            m = r["t_out"].to_period("M")
            if m in by:
                by[m].append(r["ret"])
    return list(by.values())


def first_cross(months: list, mu: float, sd: float, bar: float, rules) -> tuple:
    """Run learn.cusum_step through a sequence of months; return (the highest evidence where the pause rule may look,
    the month it first reached bar or None). It may look from pause_n trades and pause_months months with a trade."""
    c, n, seen, top, hit = 0.0, 0, 0, 0.0, None
    for mi, xs in enumerate(months):
        seen += bool(xs)
        for x in xs:
            c = learn.cusum_step(c, x, mu, sd)
            n += 1
            if n >= rules.pause_n and seen >= rules.pause_months:
                top = max(top, c)
                if hit is None and c >= bar:
                    hit = mi
    return top, hit


def calibrate(rows: list, ex: dict, runs: int = 2000, target: float = 0.01, seed: int = 1, horizon: int = 24, end=W0) -> dict:
    """Per kind, the evidence bar a kind whose edge did not change reaches in only `target` of two-year windows, the
    windows built by drawing whole calendar months of its pre-window record (so months where many trades failed together
    stay together); then how often and how fast an edge that is gone (mean 0) or reversed (mean -edge) reaches it."""
    rng = np.random.default_rng(seed)
    rules = learn.RULES[1]
    out = {}
    for k in sorted(set(KEY.values())):
        blocks = month_blocks(rows, k, end)
        mu, sd = ex[k]
        picks = rng.integers(0, len(blocks), size=(runs, horizon))
        tops = np.array([first_cross([blocks[i] for i in row], mu, sd, np.inf, rules)[0] for row in picks])
        bar = float(np.quantile(tops, 1 - target))
        power = {}
        for nm, shift in (("edge gone", mu), ("edge reversed", 2 * mu)):
            hits = [first_cross([[x - shift for x in blocks[i]] for i in row], mu, sd, bar, rules)[1] for row in picks[:500]]
            got = [h for h in hits if h is not None]
            power[nm] = (len(got) / len(hits), float(np.median(got)) + 1 if got else None)
        trades = np.mean([sum(len(blocks[i]) for i in row) for row in picks[:500]])
        out[k] = {"bar": round(bar, 2), "trades_2y": trades, "mu": mu, "sd": sd, "power": power}
        print(f"   {k:7s} {len(blocks)} months, about {trades:.0f} trades in 2 years  bar {bar:6.2f}  | edge gone: caught "
              f"{power['edge gone'][0]:.0%} (median month {power['edge gone'][1]})  edge reversed: caught {power['edge reversed'][0]:.0%}"
              f" (median month {power['edge reversed'][1]})")
    return out


def main(n_placebo: int = 200):
    t0 = time.time()
    with contextlib.redirect_stdout(io.StringIO()):
        raw = crypto_all() + us_all()
    rows_all = prepare(raw)
    ex, pool = expectations(rows_all)
    rows = sorted([r for r in rows_all if r["t_in"] >= W0], key=lambda r: r["t_in"])
    print(f"$ r42_learning_walkforward.py {n_placebo}  ({time.strftime('%Y-%m-%d %H:%M %Z')}; trades built in {time.time() - t0:.0f} s)")
    print(f"window {W0.date()} to {max(r['t_out'] for r in rows).date()}: {len(rows)} trades "
          f"({sum(not r['why'] for r in rows)} live-rule, {sum(bool(r['why']) for r in rows)} rejects)")
    print("pre-window expectations (2022-01-01 to 2024-10-31, entries):")
    for k, (m, s) in sorted(ex.items()):
        print(f"   {k:7s} n {len(pool[k]):4d}  mean {m:+.4f}  sd {s:.4f}  | window n {sum(1 for r in rows if not r['why'] and r['key'] == k):4d} "
              f"mean {np.mean([r['ret'] for r in rows if not r['why'] and r['key'] == k] or [np.nan]):+.4f}")
    for x in sorted(VERSUS):
        xs = [r["ret"] for r in rows if r["why"] == x]
        print(f"   reject {x:9s} -> {VERSUS[x]:6s} pre n {len(pool.get(x, [])):4d} mean {np.mean(pool.get(x, [np.nan])):+.4f} | window n {len(xs):4d} mean {np.mean(xs or [np.nan]):+.4f}")
    print("bars calibrated on the pre-window only (the method, not the shipped numbers):")
    with contextlib.redirect_stdout(io.StringIO()):
        cal = calibrate(rows_all, ex)
    v1 = __import__("dataclasses").replace(learn.RULES[1], pause_h={k: v["bar"] for k, v in cal.items()})
    print("   ", {k: v["bar"] for k, v in cal.items()})
    res = {}
    for name, rules in (("never", None), ("v0", learn.RULES[0]), ("v1", v1)):
        w, snap = walk(rows, ex, rules)
        C = account_w(rows, w)
        res[name] = (w, snap, C)
        st = R30.stats(C)
        print(f"\n== {name}: CAGR {st['年化']:+.1%}  Sharpe {st['夏普']:.2f}  max DD {st['最大回撤']:.1%}  end {C.iloc[-1]:.3f}  "
              f"traded {sum(1 for x in w.values() if x > 0)}  half {sum(1 for x in w.values() if 0 < x < 1)}  paused/shadow {sum(1 for i, x in w.items() if x == 0 and not rows[i]['why'])}")
        for e in (snap or {}).get("events", []):
            print(f"   {e['t'][:10]} {e['scope']:6s} {e['name']:9s} {str(e['from']):6s} -> {str(e['to']):6s} {e['rule']:8s} {e['why'][:110]}")
    base = res["never"][2].pct_change().fillna(0)
    for name in ("v0", "v1"):
        d = (res[name][2].reindex(base.index).ffill().pct_change().fillna(0) - base)
        tt = d.mean() / d.std() * np.sqrt(len(d)) if d.std() > 0 else 0.0
        print(f"paired daily difference {name} - never: mean {d.mean() * 365:+.2%}/yr, t {tt:.2f} ({len(d)} days)")
    for name, rules in (("v0", learn.RULES[0]), ("v1", v1)):
        pb = placebo(rows, ex, pool, n_placebo, rules)
        print(f"\nplacebo {name} ({pb['n']} runs, returns redrawn from each pre-window distribution):")
        for nm in pb["names"]:
            line = "  ".join(f"{rule} {pb['acts'][(nm, rule, 'runs')] / pb['n']:.0%}" for rule in ("half", "pause", "promote")
                             if (rule != "promote") == (nm in KEY.values()) or rule == "promote" and nm in VERSUS)
            print(f"   {nm:9s} runs with: {line}" + (f"  share of trades at half or less {pb['half_share'].get(nm, 0):.0%}" if nm in pb["half_share"] else ""))
    print(f"\ndone in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    if sys.argv[1:2] == ["calibrate-live"]:  # the bars learn.py ships: every month since 2022, the live system's own numbers
        from ora_probata import plans
        with contextlib.redirect_stdout(io.StringIO()):
            rows_ = prepare(crypto_all() + us_all())
        end_ = max(r["t_out"] for r in rows_).normalize().replace(day=1)
        print(f"$ r42_learning_walkforward.py calibrate-live  ({time.strftime('%Y-%m-%d %H:%M %Z')}; months 2022-01 to {end_:%Y-%m}, "
              f"plans.expect(): mean and sd from the live rules' trades since 2022; 2000 runs per kind, target 1%)")
        cal = calibrate(rows_, plans.expect(), end=end_)
        print("pause_h =", {k: v["bar"] for k, v in cal.items()})
        import dataclasses
        rules_ = dataclasses.replace(learn.RULES[1], pause_h={k: v["bar"] for k, v in cal.items()})
        win_ = sorted([r for r in rows_ if r["t_in"] >= end_ - pd.DateOffset(months=24)], key=lambda r: r["t_in"])
        pool_ = defaultdict(list)
        for r in rows_:
            if r["t_in"] >= PRE:
                pool_[r["why"] or r["key"]].append(r["ret"])
        pb = placebo(win_, plans.expect(), {k: np.array(v) for k, v in pool_.items()}, 300, rules_)
        print("check on 300 fresh iid draws (seed 7) over the last 24 months' timing:")
        for nm in pb["names"]:
            if nm in KEY.values():
                print(f"   {nm:7s} runs paused {pb['acts'][(nm, 'pause', 'runs')] / pb['n']:.1%}  runs halved {pb['acts'][(nm, 'half', 'runs')] / pb['n']:.0%}")
            else:
                print(f"   {nm:9s} runs promoted {pb['acts'][(nm, 'promote', 'runs')] / pb['n']:.1%}")
    elif sys.argv[1:2] == ["calibrate"]:
        with contextlib.redirect_stdout(io.StringIO()):
            raw_ = crypto_all() + us_all()
        rows_ = prepare(raw_)
        ex_, pool_ = expectations(rows_)
        print(f"$ r42_learning_walkforward.py calibrate  ({time.strftime('%Y-%m-%d %H:%M %Z')}; 2000 month-block runs per kind, target 1%)")
        cal = calibrate(rows_, ex_)
        print("pause_h =", {k: v["bar"] for k, v in cal.items()})
    else:
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
