"""R41b: inside the 40 plan coins, do the less traded ones drag? Each live-rule trade since 2024 (Pionex daily candles)
tagged by the coin's 90-day average daily turnover (volume x close) at the signal, split into halves across all
trades; per kind, per-trade averages and month-clustered t. Usage: python research/r41b_liquidity_split.py"""
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402

D = Path(__file__).parent / "data"

if __name__ == "__main__":
    cur = pickle.load(open(D / "pionex_plan40_1d.pkl", "rb"))
    btc = cur["BTC_USDT_PERP"]
    start = int(pd.Timestamp("2024-01-01").value // 10 ** 6)
    rows = []
    for s, bars in cur.items():
        f = pd.DataFrame(bars, columns=["t", "o", "h", "l", "c", "v"]).set_index("t")
        turn = (f.v * f.c).rolling(90).mean().shift(1)
        for t in plans.crypto_history(bars + [bars[-1]], btc + [btc[-1]], is_btc=s.startswith("BTC_"))["trades"]:
            if t.get("ret") is not None and t["ts"] >= start:
                rows.append({"coin": s.split("_")[0], "kind": f"{t['kind']}{t['grade']}", "t": pd.Timestamp(t["ts"], unit="ms"),
                             "ret": t["ret"], "turn": float(turn.get(t["ts"], np.nan))})
    T = pd.DataFrame(rows).dropna(subset=["turn"])
    T["liq"] = np.where(T.turn >= T.turn.median(), "more traded", "less traded")
    tc = lambda x: x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else float("nan")
    out = []
    for (k, lq), g in T.groupby(["kind", "liq"]):
        m = g.groupby(g.t.dt.to_period("M")).ret.mean()
        out.append({"kind": k, "liquidity": lq, "n": len(g), "avg": g.ret.mean(), "median": g.ret.median(), "win": (g.ret > 0).mean(), "t_month": tc(m)})
    pd.set_option("display.width", 200)
    print(f"median 90-day turnover at the signal: {T.turn.median() / 1e6:.1f}M USDT a day")
    print(pd.DataFrame(out).round(4).to_string(index=False))
