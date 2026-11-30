"""R38b: the crypto plans' evidence under the stricter test: live-rule trades (plans.crypto_history on the 58-coin
research set incl. dead coins, 2017-2026), t per trade vs clustered by month, raw and BTC-adjusted (BTC over the same
days; BTC's own trades excluded from the adjusted figures), by period. Usage: python research/r38b_crypto_clustered.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402

D = Path(__file__).parent / "data"


def bars(f: pd.DataFrame) -> list:
    return [[int(t.value // 10 ** 6), *map(float, r)] for t, r in zip(f.index, f[["Open", "High", "Low", "Close", "Volume"]].to_numpy())]


def tc(x) -> float:
    x = pd.Series(x).dropna()
    return float(x.mean() / (x.std(ddof=1) / np.sqrt(len(x)))) if len(x) > 2 else float("nan")


if __name__ == "__main__":
    CR = pd.read_pickle(D / "crypto.pkl")
    btc = CR["BTC"]
    bb = bars(btc)
    bc = btc.Close
    rows = []
    for c, f in CR.items():
        for t in plans.crypto_history(bars(f) + [bars(f)[-1]], bb + [bb[-1]], is_btc=c == "BTC")["trades"]:  # last bar = forming
            if t.get("ret") is None:
                continue
            t0, t1 = pd.Timestamp(t["t0"], unit="ms"), pd.Timestamp(t["t1"], unit="ms")
            mkt = float(bc.asof(t1) / bc.asof(t0) - 1) if c != "BTC" else np.nan
            rows.append({"coin": c, "kind": f"{t['kind']}{t['grade']}", "t": t0, "ret": t["ret"], "abn": t["ret"] - mkt})
    T = pd.DataFrame(rows)
    T["period"] = np.where(T.t < "2022-01-01", "2017-21", "2022-26")
    out = []
    for (k, p), g in T.groupby(["kind", "period"]):
        m = g.groupby(g.t.dt.to_period("M"))[["ret", "abn"]].mean()
        out.append({"kind": k, "period": p, "n": len(g), "months": len(m), "avg": g.ret.mean(), "abn": g.abn.mean(),
                    "t_trade": tc(g.ret), "t_month": tc(m.ret), "t_abn_month": tc(m.abn)})
    pd.set_option("display.width", 200)
    print("crypto plans by the live rules (58 coins incl. dead ones): t per trade vs clustered by month; BTC-adjusted (abn)")
    print(pd.DataFrame(out).round(4).to_string(index=False))
