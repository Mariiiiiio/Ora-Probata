"""R36: the weekly market record's earnings-gap replay (plans.pead_history, the live rule on daily bars) against the
research version (r20c_us_budget.pead) on the research data: same trades, same returns, or exit code 1. Offline, a few
seconds; part of test_all.sh. Usage: python research/r36_pead_replay_check.py"""
import contextlib
import io
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
with contextlib.redirect_stdout(io.StringIO()):
    import r20c_us_budget as B  # noqa: E402
from ora_probata import plans  # noqa: E402

research = {(t["mk"], pd.Timestamp(t["f"].index[t["i"] + 1]).date()): t["ret"] for t in B.pead(B.US)}
live = {}
for tk, e in B.E.items():
    f = B.US.get(tk)
    if f is not None:
        g = pd.DataFrame({"o": f.Open, "h": f.High, "l": f.Low, "c": f.Close})
        for t in plans.pead_history(g, [ts.to_pydatetime() for ts in e.index]):
            live[(tk, pd.Timestamp(t["t0"], unit="ms").date())] = t["ret"]
bad = set(research) ^ set(live) | {k for k in set(research) & set(live) if abs(research[k] - live[k]) > 1e-9}
print(f"earnings gaps: research {len(research)} | live-rule replay {len(live)} | differing {len(bad)}")
print("REPLAY == RESEARCH" if not bad else f"MISMATCH: {sorted(bad)[:5]}")
sys.exit(1 if bad else 0)
