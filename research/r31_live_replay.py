"""R31: the live crypto pipeline replayed on real Pionex daily candles with a simulated clock, against the research rules.
Each UTC day at 00:05 the radar's own trend_states / trend_signals run (candles cut at that day, a temp plan book, alerts
captured, budgets lifted so every signal opens); during the day plans.check sees the bar's open, its low and high in the
bar's order, and its close. Every live plan (entry date, kind, grade, entry, exit date, reason, return) is then matched
with plans.crypto_history on the same candles. Usage: python research/r31_live_replay.py [days]"""
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from ora_probata import paper as P  # noqa: E402
from ora_probata import plans as PL  # noqa: E402
from ora_probata import radar as R  # noqa: E402
from ora_probata import learn  # noqa: E402
from ora_probata import review as RV  # noqa: E402

learn.ACTIVE = 0  # this replay checks rule execution; version 1 may pause a kind on purpose, which is not a mismatch

DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 250
cache = Path(__file__).parent / "data" / "pionex_daily_plan.pkl"


def fetch(sym: str, pages: int = 3) -> list:
    out, end = {}, None
    for _ in range(pages):
        ks = P._get(f"/market/klines?symbol={sym}&interval=1D&limit=500" + (f"&endTime={end}" if end else ""))["klines"]
        for k in ks:
            out[k["time"]] = [k["time"], float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"]), float(k["volume"])]
        if len(ks) < 500:
            break
        end = min(k["time"] for k in ks) - 1
        time.sleep(0.3)
    return [out[t] for t in sorted(out)]


if cache.exists() and time.time() - cache.stat().st_mtime < 6 * 3600:
    BARS = pd.read_pickle(cache)
else:
    BARS = {}
    for c in R.PLAN_COINS:
        BARS[f"{c}_USDT_PERP"] = fetch(f"{c}_USDT_PERP")
        time.sleep(0.3)
    pd.to_pickle(BARS, cache)
FR = {s: PL._hist_frame(b) for s, b in BARS.items()}

# a sandbox: temp plan book, budgets lifted, alerts captured
tmp = Path(tempfile.mkdtemp())
PL.FILE, PL.STATE, PL._D = tmp / "plans.json", tmp / "state.json", None
PL.STATE.write_text(json.dumps({"settings": {"account": 100000.0, "risk_pct": 1.0, "max_pos_pct": 20.0, "heat_max": 1000.0, "heat_us": 1000.0}}))
PL.GROSS_MAX = 1000.0
ALERTS = []
R.alert = lambda level, kind, title, body, **k: ALERTS.append({"kind": kind, "title": title, "key": k.get("key")})
R.S["trend"].clear(); R.S["fired"].clear()
day_now = {"d": None}


def fake_daily(sym: str, day: str) -> pd.DataFrame:
    f = FR[sym]
    return f[f.index < pd.Timestamp(day)]


R._perp_daily = fake_daily
R.mid = lambda s: (lambda f: float(f.Close.iloc[-1]) if len(f) else None)(FR[s][FR[s].index < pd.Timestamp(day_now["d"])]) if s in FR else None

last = max(f.index[-1] for f in FR.values())
start = last - pd.Timedelta(days=DAYS)
for d in pd.date_range(start, last, freq="D"):
    day_now["d"] = d.strftime("%Y-%m-%d")
    now = datetime(d.year, d.month, d.day, 0, 5, tzinfo=timezone.utc)
    R.trend_states(now, budget=999)
    R.trend_signals(now)
    # the day's bar, in path order (up bars low first, down bars high first)
    for s, f in FR.items():
        if d not in f.index:
            continue
    rows = {s: f.loc[d] for s, f in FR.items() if d in f.index}
    seq = [("Open", 10)]
    for name, minute in seq + [("path1", 8 * 60), ("path2", 16 * 60), ("Close", 23 * 60 + 50)]:
        q = {}
        for s, b in rows.items():
            up = b.Close >= b.Open
            q[s] = float(b.Open if name == "Open" else b.Close if name == "Close" else (b.Low if up else b.High) if name == "path1" else (b.High if up else b.Low))
        PL.check(q, now=(now + timedelta(minutes=minute - 5)).timestamp())

live = PL.load()
plans_ = [*live["closed"], *[{**p, "open": True} for p in live["open"].values()], *[{**p, "unfilled": True} for p in live.get("unfilled", [])]]
print(f"replayed {DAYS} days to {last.date()}: live plans {len(plans_)} (closed {len(live['closed'])}, open {len(live['open'])}), "
      f"unfilled limits {len(live.get('unfilled', []))}, shadow closed {len(live.get('shadow_closed', []))}, alerts {len(ALERTS)}")
# the research rules on the same candles, inside the same window
btc = BARS["BTC_USDT_PERP"]
res = []
for s, b in BARS.items():
    for t in PL.crypto_history(b, btc, is_btc=s.startswith("BTC_"))["trades"]:
        if pd.Timestamp(t["t0"], unit="ms") >= start - pd.Timedelta(days=1):
            res.append({**t, "sym": s})
key = lambda sym, kind, t0: (sym, kind, pd.Timestamp(t0).strftime("%Y-%m-%d"))
L = {}
for p in plans_:
    sig_day = (pd.Timestamp(p["day"]) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")  # the pass on day D acts on bar D-1
    L[(p["sym"], p["kind"], sig_day)] = p
Rm = {}
for t in res:
    Rm[key(t["sym"], t["kind"], pd.Timestamp(t["ts"], unit="ms"))] = t  # by the signal bar (B limits fill later)
# B limits: research t0 is the fill bar; live day is the signal pass. Match B dips by signal day via p0 instead.
both = set(L) & set(Rm)
only_live = sorted(set(L) - set(Rm))
only_res = sorted(set(Rm) - set(L))
print(f"matched {len(both)} | only live {len(only_live)} | only research {len(only_res)}")
for k in only_live[:12]:
    p = L[k]
    print("  only live:", k, p["grade"], "pending" if p.get("pending") else "", p.get("why"), round(p["entry"], 4))
for k in only_res[:12]:
    t = Rm[k]
    print("  only research:", k, t["grade"], "filled" if t.get("filled") else "unfilled", round(t["p0"], 4))
diffs = []
for k in sorted(both):
    p, t = L[k], Rm[k]
    if p.get("open") or t.get("open") or p.get("unfilled") or not t.get("filled"):
        if not p.get("pending") and not t.get("pending") and bool(p.get("unfilled")) != (not t.get("filled")):
            diffs.append((k, "fill status", "live unfilled" if p.get("unfilled") else "live filled", "research filled" if t.get("filled") else "research unfilled"))
        continue
    if p["grade"] != t["grade"] or abs(p["entry"] / t["p0"] - 1) > 1e-6 or (p.get("why") != t.get("why")) or abs((p["ret"] or 0) - (t["ret"] or 0)) > 0.02:
        diffs.append((k, p["grade"], t["grade"], round(p["entry"], 4), round(t["p0"], 4), p.get("why"), t.get("why"), round(p["ret"] or 0, 4), round(t["ret"] or 0, 4)))
print(f"closed in both: {sum(1 for k in both if not L[k].get('open') and not Rm[k].get('open'))} | differing: {len(diffs)}")
for x in diffs[:15]:
    print("  diff:", x)
_hist = {}
for _t in res:
    _hist.setdefault(_t["sym"], []).append(_t)
# the daily review over the same days: every closed plan in exactly one day's review, its return equal to the one
# recomputed from its own prices, and the review's rule check agreeing with the match above
from collections import Counter as _Counter
_seen, _rows = _Counter(), []
for _d in pd.date_range(start - pd.Timedelta(days=2), last + pd.Timedelta(days=2), freq="D"):
    for _r in RV.build(_d.date(), live, history=lambda s: _hist.get(s), downtime=lambda a, b: 0.0, outcomes=[]).get("closed", []):
        _seen[(_r["sym"], _r["closed"])] += 1
        _rows.append(_r)
_want = _Counter((c["sym"], c["closed"]) for c in live["closed"] if c.get("ret") is not None)
_missing = [k for k in _want if _seen[k] != _want[k]]
_missing += [k for k in _want if pd.Timestamp(k[1]).tz_convert(None) > pd.Timestamp(last) + pd.Timedelta(days=2)]  # a close stamped by the wall clock, not the replay's
_ret_bad = [r for r in _rows if not r.get("ret_ok")]
_rule_bad = [r for r in _rows if r["rule"]["status"] != "一致"]
print(f"daily review over the replay: {len(_rows)} closed plans, each in one review: {'yes' if not _missing else len(_missing)} | "
      f"return recomputed from prices equal: {len(_rows) - len(_ret_bad)}/{len(_rows)} | rule check agrees: {len(_rows) - len(_rule_bad)}/{len(_rows)}")
for _r in (_ret_bad + _rule_bad)[:8]:
    print("  review:", _r["sym"], _r["closed"], _r["rule"]["detail"], _r.get("ret_again"), _r["ret"])
shutil.rmtree(tmp, ignore_errors=True)
bad = len(only_live) + len(only_res) + len(diffs) + len(_missing) + len(_ret_bad) + len(_rule_bad)
print("LIVE == RESEARCH" if not bad else f"MISMATCHES: {bad}")
sys.exit(1 if bad else 0)  # a regression check: run after any change to the crypto signal code
