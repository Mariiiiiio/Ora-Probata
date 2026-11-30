"""R6b: stops, time stops and the limit/close entry for the crypto RSI(2) < 5 dip (uptrend, BTC above its 200-day)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import FEE, FUND, NOW  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402
D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
btc_up = btc > btc.rolling(200).mean()
rows = []
for nm, kw in (("無停損", {}), ("停損 1.5ATR", {"sl": 1.5}), ("停損 2ATR", {"sl": 2.0}), ("停損 3ATR", {"sl": 3.0}), ("最多 5 天", {"max_hold": 5}),
               ("最多 10 天", {"max_hold": 10}), ("停利 1R(2ATR)", {"tp": 1.0}), ("停損3+停利1R", {"sl": 3.0, "tp": 0.67})):
    trades, pnl = [], []
    for k, f in cr.items():
        c = f.Close
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & btc_up.reindex(f.index).ffill().fillna(False)
        ts = simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), atr(f).to_numpy(), fee=FEE, fund=FUND, **kw)
        for t in ts:
            t["coin"] = k
        trades += ts
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    s = stats(trades)
    T = pd.DataFrame(trades)
    rows.append({"variant": nm, "n": s["n"], "win": s["win"], "avg": s["avg"], "med": s["med"], "pf": s["pf"], "hold": s["hold"], "worst": s["worst"],
                 **curve_stats(P), "sh1": curve_stats(P[P.index < "2022-01-01"])["sharpe"], "sh2": curve_stats(P[P.index >= "2022-01-01"])["sharpe"],
                 "now_avg": T[T.coin.isin(NOW)].ret.mean(), "now_n": int(T.coin.isin(NOW).sum())})
pd.set_option("display.width", 230)
print(pd.DataFrame(rows).round(4).to_string(index=False))
