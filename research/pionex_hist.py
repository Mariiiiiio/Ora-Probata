"""Download Pionex perp klines back to listing (endTime paging, 500 bars a request, under the 10 req/s limit).
Usage: python research/pionex_hist.py 60M   -> research/data/pionex_60M.pkl  {symbol: DataFrame(Open High Low Close Volume)}"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parents[1]))
from ora_probata import paper as P  # noqa: E402

STOCKS = ["SPY", "QQQ", "AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "TSM", "NFLX", "PLTR", "COIN",
          "MSTR", "MU", "LITE", "CRCL", "SLV", "USO"]
SYMS = [f"{s}X_USDT_PERP" for s in STOCKS] + ["BTC_USDT_PERP", "ETH_USDT_PERP"]


def history(sym: str, iv: str, pause: float = 0.2) -> pd.DataFrame:
    rows, end = [], None
    while True:
        q = f"/market/klines?symbol={sym}&interval={iv}&limit=500" + (f"&endTime={end}" if end else "")
        try:
            ks = P._get(q)["klines"]
        except RuntimeError:  # endTime before the listing
            break
        if not ks:
            break
        rows += ks
        first = min(k["time"] for k in ks)
        if len(ks) < 500 or (end and first >= end):
            break
        end = first - 1
        time.sleep(pause)
    f = pd.DataFrame(rows).drop_duplicates("time")
    f.index = pd.to_datetime(f.time, unit="ms", utc=True)
    f = f.rename(columns=str.capitalize)[["Open", "High", "Low", "Close", "Volume"]].astype(float).sort_index()
    return f[f.Close > 0]


if __name__ == "__main__":
    iv = sys.argv[1] if len(sys.argv) > 1 else "60M"
    out = {}
    for s in SYMS:
        out[s] = history(s, iv)
        print(s, len(out[s]), out[s].index[0], flush=True)
    pd.to_pickle(out, Path(__file__).parent / "data" / f"pionex_{iv}.pkl")
