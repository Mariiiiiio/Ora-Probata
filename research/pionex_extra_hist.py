"""Pionex perp candles of the 20 plan coins outside the 20 streamed ones (radar.PLAN_EXTRA): daily as far back as
Pionex serves them, hourly for the last ~14 months (all Pionex keeps). A second, independent universe for research that
needs intraday prices (r35). Saved to research/data/pionex_extra_1d.pkl / pionex_extra_1h.pkl.
Usage: python research/pionex_extra_hist.py"""
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import paper as P  # noqa: E402

D = Path(__file__).parent / "data"
COINS = ["AAVE", "CRV", "HBAR", "XLM", "ETC", "FIL", "ATOM", "INJ", "TAO", "PEPE", "ONDO", "WLD", "APT", "ARB", "OP", "ENA", "SHIB",
         "ALGO", "RENDER", "FET"]


def pages(sym: str, iv: str, step_ms: int, max_pages: int) -> pd.DataFrame:
    rows, end = {}, int(time.time() * 1000)
    for _ in range(max_pages):
        for attempt in range(3):
            try:
                ks = P._get(f"/market/klines?symbol={sym}&interval={iv}&limit=500&endTime={end}")["klines"]
                break
            except RuntimeError:  # "endTime param error": older than Pionex keeps
                ks = []
                break
            except OSError:
                time.sleep(2 + 3 * attempt)
                ks = None
        time.sleep(0.35)
        if not ks:
            break
        for k in ks:
            rows[k["time"]] = (float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"]), float(k["volume"]))
        first = min(k["time"] for k in ks)
        if len(ks) < 500 or first >= end:
            break
        end = first - step_ms
    f = pd.DataFrame.from_dict(rows, orient="index", columns=["Open", "High", "Low", "Close", "Volume"]).sort_index()
    f.index = pd.to_datetime(f.index, unit="ms", utc=True)
    return f


if __name__ == "__main__":
    daily, hourly = {}, {}
    for c in COINS:
        s = f"{c}_USDT_PERP"
        d = pages(s, "1D", 86_400_000, 4)
        h = pages(s, "60M", 3_600_000, 25)
        if len(d) and len(h):
            d.index = d.index.tz_localize(None).normalize()
            daily[c], hourly[c] = d, h
        print(c, len(d), d.index[0].date() if len(d) else None, len(h), h.index[0] if len(h) else None, flush=True)
    pd.to_pickle(daily, D / "pionex_extra_1d.pkl")
    pd.to_pickle(hourly, D / "pionex_extra_1h.pkl")
