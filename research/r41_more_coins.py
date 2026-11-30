"""R41: would more coins help? The live crypto plans run on 40 coins; the other Pionex perps with 400+ days of history
(research/data/pionex_more_coins_1d.pkl, ranked by 24h turnover) replayed by the same live rules (plans.crypto_history
on Pionex daily candles), against the current 40 over the same window. Usage: python research/r41_more_coins.py"""
import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402
from ora_probata import radar as R  # noqa: E402

D = Path(__file__).parent / "data"


def trades(bars_by_sym: dict, btc: list, start_ms: int, label: str) -> list:
    out = []
    for s, bars in bars_by_sym.items():
        c = s.split("_")[0]
        for t in plans.crypto_history(bars + [bars[-1]], btc + [btc[-1]], is_btc=c == "BTC")["trades"]:
            if t.get("ret") is not None and t["ts"] >= start_ms:
                out.append({"set": label, "coin": c, "kind": f"{t['kind']}{t['grade']}", "t": pd.Timestamp(t["ts"], unit="ms"), "ret": t["ret"]})
    return out


if __name__ == "__main__":
    more = pickle.load(open(D / "pionex_more_coins_1d.pkl", "rb"))
    cur_f = D / "pionex_plan40_1d.pkl"
    if cur_f.exists():
        cur = pickle.load(open(cur_f, "rb"))
    else:
        cur = {}
        for c in R.PLAN_COINS:
            cur[f"{c}_USDT_PERP"] = R._daily(f"{c}_USDT_PERP")
            time.sleep(0.3)
        pickle.dump(cur, open(cur_f, "wb"))
    btc = cur["BTC_USDT_PERP"]
    start = int(pd.Timestamp("2024-01-01").value // 10 ** 6)
    T = pd.DataFrame(trades(cur, btc, start, "current 40") + trades(more, btc, start, f"other {len(more)}"))
    T["half"] = np.where(T.t < "2025-06-01", "2024-25H1", "2025H2-26")
    tc = lambda s: s.mean() / (s.std(ddof=1) / np.sqrt(len(s))) if len(s) > 2 else float("nan")
    rows = []
    for (k, st), g in T.groupby(["kind", "set"]):
        m = g.groupby(g.t.dt.to_period("M")).ret.mean()
        h = g.groupby("half").ret.mean()
        rows.append({"kind": k, "set": st, "n": len(g), "avg": g.ret.mean(), "median": g.ret.median(), "win": (g.ret > 0).mean(),
                     "t_month": tc(m), "1st": h.get("2024-25H1"), "2nd": h.get("2025H2-26"), "worst": g.ret.min()})
    pd.set_option("display.width", 200)
    print("live-rule trades since 2024 on Pionex daily candles: current plan coins vs the other liquid perps")
    print(pd.DataFrame(rows).round(4).to_string(index=False))
    print("\nper coin (other set), trades and average:")
    o = T[T.set != "current 40"].groupby("coin").ret.agg(["size", "mean"]).sort_values("size", ascending=False)
    print(o.round(3).T.to_string())
