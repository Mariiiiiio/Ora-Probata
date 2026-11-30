"""R3e: the weekend fade's live trigger vs the researched one, on Pionex 5-minute candles of the last weekends Pionex still
serves. Research: the first hourly close 2.5% from Friday's close between Saturday 12:00 and Sunday 17:00 New York. Live:
the first 5-minute close 2.5% away that was also 2.5% away (same side) five minutes earlier. Both: entry at that close,
take-profit half way back, stop at three times the move, out Monday 09:00; 0.16% costs. Usage: python research/r3e_weekend_live_rule.py"""
import sys
import time
import warnings
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

warnings.filterwarnings("ignore")
sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import paper as P  # noqa: E402

ET = ZoneInfo("America/New_York")
D = Path(__file__).parent / "data"
cache = D / "pionex_5m_weekends.pkl"
MONDAYS = [datetime(2026, 9, 28, 9, 0, tzinfo=ET) + timedelta(days=7 * k) for k in range(5)]
syms = [x["symbol"] for x in P._get("/common/symbols?type=PERP")["symbols"]
        if x["symbol"].endswith("X_USDT_PERP") and int(x.get("basePrecision", 0)) == 2 and int(x.get("quotePrecision", 0)) == 2]
tk = {x["symbol"]: float(x["amount"] or 0) for x in P._get("/market/tickers?type=PERP")["tickers"]}
syms = sorted(syms, key=lambda s: -tk.get(s, 0))[:60]


def page(sym, end):
    for attempt in range(3):  # network hiccups: retry, then give up on this page
        try:
            ks = P._get(f"/market/klines?symbol={sym}&interval=5M&limit=500&endTime={int(end.timestamp() * 1000)}")["klines"]
            return {k["time"]: (float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"])) for k in ks}
        except OSError:
            time.sleep(2 + 3 * attempt)
    return {}


if cache.exists():
    BARS = pd.read_pickle(cache)
else:
    BARS = {}
    for s in syms:
        rows = {}
        for mon in MONDAYS:
            try:
                rows.update(page(s, mon))
                time.sleep(0.3)
                rows.update(page(s, mon - timedelta(hours=41, minutes=35)))
                time.sleep(0.3)
            except RuntimeError:
                pass
        if rows:
            f = pd.DataFrame.from_dict(rows, orient="index", columns=["o", "h", "l", "c"]).sort_index()
            f.index = pd.to_datetime(f.index, unit="ms", utc=True).tz_convert(ET)
            BARS[s] = f
    pd.to_pickle(BARS, cache)
names = [s[:-11] for s in BARS]
Y = yf.download(names, period="3mo", auto_adjust=False, progress=False, group_by="ticker", threads=True)
COST = 0.0016


def trade(f, i, ref, until):
    """From bar i's close: take-profit half way back to ref, stop at three times the move, else out at `until`."""
    e = float(f.c.iloc[i]); move = e - ref; side = -1 if move > 0 else 1
    tp, sl = e - 0.5 * move, e + 2.0 * move
    path = f.iloc[i + 1:]
    path = path[path.index < until + timedelta(minutes=5)]
    for _, b in path.iterrows():
        if (side < 0 and b.h >= sl) or (side > 0 and b.l <= sl):
            return side * (sl / e - 1) - COST, "stop"
        if (side < 0 and b.l <= tp) or (side > 0 and b.h >= tp):
            return side * (tp / e - 1) - COST, "tp"
    return (side * (float(path.c.iloc[-1]) / e - 1) - COST, "time") if len(path) else (np.nan, "none")


rows = []
for s, f in BARS.items():
    t = s[:-11]
    try:
        yc = Y[t]["Close"].dropna()
    except KeyError:
        continue
    for mon in MONDAYS:
        fri = yc[yc.index < pd.Timestamp(mon.date()) - pd.Timedelta(days=2)]
        if not len(fri):
            continue
        ref = float(fri.iloc[-1])
        sat12, sun17 = mon - timedelta(hours=45), mon - timedelta(hours=16)
        w = f[(f.index >= sat12 - timedelta(minutes=5)) & (f.index < sun17)]
        if len(w) < 50:
            continue
        dev = w.c / ref - 1
        hit = (dev.abs() >= 0.025)
        # live: this 5-minute close and the one before both away on the same side
        live_i = next((k for k in range(1, len(w)) if hit.iloc[k] and hit.iloc[k - 1] and np.sign(dev.iloc[k]) == np.sign(dev.iloc[k - 1])), None)
        # research: hourly closes (the 5-minute bar ending on the hour)
        ends = w.index + timedelta(minutes=5)
        hour_k = [k for k in range(len(w)) if ends[k].minute == 0 and hit.iloc[k]]
        res_i = hour_k[0] if hour_k else None
        out = {"sym": t, "mon": mon.date()}
        for nm, k in (("live", live_i), ("research", res_i)):
            if k is None:
                continue
            gi = f.index.get_loc(w.index[k])
            r, why = trade(f, gi, ref, mon)
            out[nm], out[f"{nm}_why"], out[f"{nm}_t"], out[f"{nm}_dev"] = r, why, w.index[k], float(dev.iloc[k])
        if "live" in out or "research" in out:
            rows.append(out)
T = pd.DataFrame(rows)
pd.set_option("display.width", 220)
print("perps", len(BARS), "weekends", len(MONDAYS), "| events: live", T.live.notna().sum(), "research", T.research.notna().sum(),
      "both", (T.live.notna() & T.research.notna()).sum())
for nm in ("live", "research"):
    x = T[nm].dropna()
    print(f"{nm:8s} n={len(x)} avg={x.mean():+.4f} win={(x > 0).mean():.2f} | exits {T[f'{nm}_why'].value_counts().to_dict()}")
B = T.dropna(subset=["live", "research"])
print(f"same events: live {B.live.mean():+.4f} vs research {B.research.mean():+.4f} | live earlier by "
      f"{(B.research_t - B.live_t).dt.total_seconds().median() / 60:.0f} min median")
only = T[T.live.notna() & T.research.isna()]
print(f"live-only triggers (never closed an hour 2.5% away): n={len(only)} avg={only.live.mean():+.4f} win={(only.live > 0).mean():.2f}")
print(T.groupby("mon")[["live", "research"]].mean().round(4).to_string())
T.to_pickle(D / "r3e.pkl")
