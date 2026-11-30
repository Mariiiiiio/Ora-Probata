"""R32: the live US RSI(2) pipeline replayed on real daily bars (Yahoo, research/data/us.pkl) with a simulated clock,
against plans.us_history. Each session at 17:00 New York radar.us_signals runs on frames cut at that day (a temp plan book,
budgets lifted, every ticker treated as a validated perp); during the next session plans.check sees its open, low and
high in the bar's order, and its close (16:01). Usage: python research/r32_us_replay.py [sessions] [names]"""
import json
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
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

N = int(sys.argv[1]) if len(sys.argv) > 1 else 250
K = int(sys.argv[2]) if len(sys.argv) > 2 else 40
Y = pd.read_pickle(Path(__file__).parent / "data" / "us.pkl")
names = [t for t in Y if t != "SPY"][:K]
FR = {t: pd.DataFrame({"o": f.Open, "h": f.High, "l": f.Low, "c": f.Close}).dropna() for t, f in Y.items() if t in names or t == "SPY"}

tmp = Path(tempfile.mkdtemp())
PL.FILE, PL.STATE, PL._D = tmp / "plans.json", tmp / "state.json", None
PL.STATE.write_text(json.dumps({"settings": {"account": 100000.0, "risk_pct": 1.0, "max_pos_pct": 20.0, "heat_max": 1000.0, "heat_us": 1000.0}}))
PL.GROSS_MAX = 1000.0
ALERTS = []
R.alert = lambda level, kind, title, body, **k: ALERTS.append({"kind": kind, "title": title})
R.us_tickers = lambda F: [(t, f"{t}X_USDT_PERP") for t in F if t != "SPY"]
R.S["fired"].clear()
days = FR["SPY"].index[-N - 1:]
for d0, d1 in zip(days[:-1], days[1:]):
    F = {t: f[f.index <= d0] for t, f in FR.items()}
    R.S.pop("us_day", None)
    now = datetime(d0.year, d0.month, d0.day, 17, 0, tzinfo=P.ET)
    R.us_signals(lambda F=F: F, now)
    # the next session, in path order, then its close after 16:00 (time exits)
    q_bars = {f"{t}X_USDT_PERP": f.loc[d1] for t, f in FR.items() if t != "SPY" and d1 in f.index}
    base = datetime(d1.year, d1.month, d1.day, tzinfo=P.ET)
    for name, hh, mm in (("o", 9, 31), ("p1", 11, 0), ("p2", 14, 0), ("c", 16, 1)):
        q = {}
        for s, b in q_bars.items():
            up = b.c >= b.o
            q[s] = float(b.o if name == "o" else b.c if name == "c" else (b.l if up else b.h) if name == "p1" else (b.h if up else b.l))
        PL.check(q, now=(base + timedelta(hours=hh, minutes=mm)).timestamp())
live = PL.load()
L = {}
for p in [*live["closed"], *[{**p, "open": True} for p in live["open"].values()]]:
    L[(p["sym"], p["day"])] = p
Rm, _hist = {}, {}
for t in names:
    _hist[f"{t}X_USDT_PERP"] = PL.us_history(FR[t], FR["SPY"].c)["trades"]
    for x in _hist[f"{t}X_USDT_PERP"]:
        dd = pd.Timestamp(x["t0"], unit="ms")
        if dd >= days[0]:
            Rm[(f"{t}X_USDT_PERP", dd.strftime("%Y-%m-%d"))] = x
both, only_l, only_r = set(L) & set(Rm), sorted(set(L) - set(Rm)), sorted(set(Rm) - set(L))
print(f"replayed {N} sessions on {len(names)} names: live plans {len(L)} (closed {len(live['closed'])}), research {len(Rm)} | "
      f"matched {len(both)}, only live {len(only_l)}, only research {len(only_r)}")
for k in only_l[:8]:
    print("  only live:", k, L[k].get("why"), round(L[k]["entry"], 2))
for k in only_r[:8]:
    print("  only research:", k, Rm[k].get("why"), round(Rm[k]["p0"], 2))
diffs = []
for k in sorted(both):
    p, x = L[k], Rm[k]
    if p.get("open") or x.get("open"):
        continue
    if abs(p["entry"] / x["p0"] - 1) > 1e-6 or abs((p["ret"] or 0) - (x["ret"] or 0)) > 0.005:
        diffs.append((k, round(p["entry"], 2), round(x["p0"], 2), p.get("why"), x.get("why"), round(p["ret"], 4), round(x["ret"], 4)))
print(f"closed in both: {sum(1 for k in both if not L[k].get('open') and not Rm[k].get('open'))} | differing: {len(diffs)}")
for d_ in diffs[:12]:
    print("  diff:", d_)
# the daily review over the same days: every closed plan in exactly one day's review, its return equal to the one
# recomputed from its own prices, and the review's rule check agreeing with the match above
from collections import Counter as _Counter
_seen, _rows = _Counter(), []
for _d in pd.date_range(days[0] - pd.Timedelta(days=2), days[-1] + pd.Timedelta(days=2), freq="D"):
    for _r in RV.build(_d.date(), live, history=lambda s: _hist.get(s), downtime=lambda a, b: 0.0, outcomes=[]).get("closed", []):
        _seen[(_r["sym"], _r["closed"])] += 1
        _rows.append(_r)
_want = _Counter((c["sym"], c["closed"]) for c in live["closed"] if c.get("ret") is not None)
_missing = [k for k in _want if _seen[k] != _want[k]]
_missing += [k for k in _want if pd.Timestamp(k[1]).tz_convert(None) > pd.Timestamp(days[-1]) + pd.Timedelta(days=2)]  # a close stamped by the wall clock, not the replay's
_ret_bad = [r for r in _rows if not r.get("ret_ok")]
_rule_bad = [r for r in _rows if r["rule"]["status"] != "一致"]
print(f"daily review over the replay: {len(_rows)} closed plans, each in one review: {'yes' if not _missing else len(_missing)} | "
      f"return recomputed from prices equal: {len(_rows) - len(_ret_bad)}/{len(_rows)} | rule check agrees: {len(_rows) - len(_rule_bad)}/{len(_rows)}")
for _r in (_ret_bad + _rule_bad)[:8]:
    print("  review:", _r["sym"], _r["closed"], _r["rule"]["detail"], _r.get("ret_again"), _r["ret"])
shutil.rmtree(tmp, ignore_errors=True)
bad = len(only_l) + len(only_r) + len(diffs) + len(_missing) + len(_ret_bad) + len(_rule_bad)
print("LIVE == RESEARCH" if not bad else f"MISMATCHES: {bad}")
sys.exit(1 if bad else 0)
