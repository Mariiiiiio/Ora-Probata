"""Binance USD-M perpetual funding history (public API, back to 2019-09) as a proxy for crypto crowding, for every coin
in research/data/crypto.pkl that lists there. -> research/data/funding.pkl {coin: Series (UTC time -> rate per 8h)}"""
import json, time, urllib.request
from pathlib import Path
import pandas as pd
D = Path(__file__).parent / "data"
coins = sorted(pd.read_pickle(D / "crypto.pkl"))
out = {}
for c in coins:
    sym, rows, start = f"{c}USDT", [], 1567296000000  # 2019-09-01
    while True:
        url = f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={sym}&limit=1000&startTime={start}"
        try:
            d = json.loads(urllib.request.urlopen(url, timeout=20).read())
        except Exception as e:
            print(c, "error", str(e)[:80]); break
        if not isinstance(d, list) or not d:
            break
        rows += d
        start = d[-1]["fundingTime"] + 1
        if len(d) < 1000:
            break
        time.sleep(0.3)
    if rows:
        s = pd.Series({pd.Timestamp(r["fundingTime"], unit="ms", tz="UTC"): float(r["fundingRate"]) for r in rows}).sort_index()
        out[c] = s
        print(c, len(s), s.index[0].date(), flush=True)
    time.sleep(0.3)
pd.to_pickle(out, D / "funding.pkl")
