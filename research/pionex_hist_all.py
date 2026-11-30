"""Hourly Pionex history for every validated stock perp not in research/data/pionex_60M.pkl -> pionex_60M_more.pkl"""
import sys, time
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parents[1]))
sys.path.insert(0, str(Path(__file__).parent))
from pionex_hist import history  # noqa: E402
from ora_probata import app  # noqa: E402
have = set(pd.read_pickle(Path(__file__).parent / "data" / "pionex_60M.pkl"))
names = [t for t in app.us_universe() if f"{t}X_USDT_PERP" not in have]
out = {}
for t in names:
    s = f"{t}X_USDT_PERP"
    try:
        out[s] = history(s, "60M", pause=0.25)
        print(s, len(out[s]), out[s].index[0], flush=True)
    except Exception as e:
        print(s, "error", e, flush=True)
pd.to_pickle(out, Path(__file__).parent / "data" / "pionex_60M_more.pkl")
print("done", len(out))
