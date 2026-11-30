"""R33: the live earnings-gap pipeline replayed on real data against the research rule (r20c.pead: gap >= 10%, or >= 7%
above the 60-day; bought at the open, 2.5 ATR stop, 15 sessions). Each session at 09:45 New York radar.pead_signals runs on
Yahoo bars cut at that day (its open known; no live quote, so the open is the price) with the report times from
research/data/earnings.pkl; plans.check then sees the session's low/high in order and its close (16:01).
Usage: python research/r33_pead_replay.py [sessions]"""
import contextlib
import io
import json
import shutil
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).parent))
from ora_probata import paper as P  # noqa: E402
from ora_probata import plans as PL  # noqa: E402
from ora_probata import radar as R  # noqa: E402
from ora_probata import learn  # noqa: E402
from ora_probata import review as RV  # noqa: E402

learn.ACTIVE = 0  # this replay checks rule execution; version 1 may pause a kind on purpose, which is not a mismatch

with contextlib.redirect_stdout(io.StringIO()):
    import r20c_us_budget as C20  # noqa: E402

N = int(sys.argv[1]) if len(sys.argv) > 1 else 500
D = Path(__file__).parent / "data"
E = pd.read_pickle(D / "earnings.pkl")
Y = pd.read_pickle(D / "us.pkl")
names = [t for t in E if t in Y]
FR = {t: pd.DataFrame({"o": Y[t].Open, "h": Y[t].High, "l": Y[t].Low, "c": Y[t].Close}).dropna() for t in names}
TIMES = {t: tuple(ts.tz_convert("UTC").to_pydatetime() for ts in E[t].index) for t in names}

tmp = Path(tempfile.mkdtemp())
PL.FILE, PL.STATE, PL._D = tmp / "plans.json", tmp / "state.json", None
PL.STATE.write_text(json.dumps({"settings": {"account": 100000.0, "risk_pct": 1.0, "max_pos_pct": 20.0, "heat_max": 1000.0, "heat_us": 1000.0}}))
PL.GROSS_MAX = 1000.0
R.alert = lambda *a, **k: None
R.us_tickers = lambda F: [(t, f"{t}X_USDT_PERP") for t in F]
R.S["fired"].clear(); R.S["q"].clear()
days = Y["SPY"].index[-N:]
for d in days:
    F = {t: f[f.index <= d] for t, f in FR.items()}
    R.pead_signals(lambda F=F: F, lambda: TIMES, datetime(d.year, d.month, d.day, 9, 45, tzinfo=P.ET))
    bars = {f"{t}X_USDT_PERP": f.loc[d] for t, f in FR.items() if d in f.index}
    base = datetime(d.year, d.month, d.day, tzinfo=P.ET)
    for name, hh, mm in (("p1", 11, 0), ("p2", 14, 0), ("c", 16, 1)):
        q = {}
        for s, b in bars.items():
            up = b.c >= b.o
            q[s] = float(b.c if name == "c" else (b.l if up else b.h) if name == "p1" else (b.h if up else b.l))
        PL.check(q, now=(base + timedelta(hours=hh, minutes=mm)).timestamp())
live = PL.load()
L = {(p["sym"], p["day"]): p for p in [*live["closed"], *[{**p, "open": True} for p in live["open"].values()]]}
Rm = {}
for x in C20.pead({t: Y[t] for t in names}):
    day = pd.Timestamp(x["f"].index[x["i"] + 1])
    if day >= days[0] and day <= days[-1]:
        Rm[(f"{x['mk']}X_USDT_PERP", day.strftime("%Y-%m-%d"))] = x
both, only_l, only_r = set(L) & set(Rm), sorted(set(L) - set(Rm)), sorted(set(Rm) - set(L))
print(f"replayed {len(days)} sessions on {len(names)} names: live plans {len(L)}, research {len(Rm)} | matched {len(both)}, "
      f"only live {len(only_l)}, only research {len(only_r)}")
for k in only_l[:8]:
    print("  only live:", k, round(L[k]["gap"], 3))
for k in only_r[:8]:
    print("  only research:", k)
diffs, gaps = [], []
for k in sorted(both):
    p, x = L[k], Rm[k]
    if p.get("open") or x["j"] >= len(x["f"]) - 1:
        continue
    if abs((p["ret"] or 0) - x["ret"]) > 0.005:
        f = FR[k[0][:-11]]
        xd = pd.Timestamp(p["closed"]).tz_convert(P.ET).normalize().tz_localize(None)
        if p.get("why") == "stop" and xd in f.index and f.o.loc[xd] <= p["stop"]:
            gaps.append(k)  # opened through the stop: research fills at the open, the live record at the stop (no overnight path here)
            continue
        diffs.append((k, p.get("why"), round(p["ret"], 4), round(x["ret"], 4)))
print(f"closed in both: {sum(1 for k in both if not L[k].get('open'))} | differing: {len(diffs)} | gap-through-stop (expected): {len(gaps)}")
for d_ in diffs[:12]:
    print("  diff:", d_)
# the daily review over the same sessions: every closed plan in exactly one day's review, its return equal to the one
# recomputed from its own prices, no close stamped by the wall clock (earnings gaps get no rule replay in the review)
from collections import Counter as _Counter
_seen, _rows = _Counter(), []
for _d in pd.date_range(days[0] - pd.Timedelta(days=2), days[-1] + pd.Timedelta(days=2), freq="D"):
    for _r in RV.build(_d.date(), live, downtime=lambda a, b: 0.0, outcomes=[]).get("closed", []):
        _seen[(_r["sym"], _r["closed"])] += 1
        _rows.append(_r)
_want = _Counter((c["sym"], c["closed"]) for c in live["closed"] if c.get("ret") is not None)
_missing = [k for k in _want if _seen[k] != _want[k]]
_missing += [k for k in _want if pd.Timestamp(k[1]).tz_convert(None) > pd.Timestamp(days[-1]) + pd.Timedelta(days=2)]
_ret_bad = [r for r in _rows if not r.get("ret_ok")]
print(f"daily review over the replay: {len(_rows)} closed plans, each in one review: {'yes' if not _missing else len(_missing)} | "
      f"return recomputed from prices equal: {len(_rows) - len(_ret_bad)}/{len(_rows)}")
shutil.rmtree(tmp, ignore_errors=True)
bad = len(only_l) + len(only_r) + len(diffs) + len(_missing) + len(_ret_bad)
print("LIVE == RESEARCH" if not bad else f"MISMATCHES: {bad}")
sys.exit(1 if bad else 0)
