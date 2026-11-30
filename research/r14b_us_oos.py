"""R14b: out of sample for the US RSI(2) dip rules: 1995-2004 (designed on 2005-2026), large caps that traded then,
including the 2000-2002 crash. Old rule (RSI(2) < 10 above the 200-day) vs the refined one (< 5, SPY above its 200-day)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd, yfinance as yf
sys.path.insert(0, str(Path(__file__).parent))
from r2_us import first, rsi  # noqa: E402
from sim import atr, book, curve_stats, daily_pnl, simulate, stats  # noqa: E402
D = Path(__file__).parent / "data"
us = pd.read_pickle(D / "us.pkl")
names = [t for t in us if t not in ("CRCL", "PLTR", "COIN", "MSTR", "TSLA", "META", "GOOGL", "AVGO", "NFLX")]
cache = D / "us_old.pkl"
if cache.exists():
    old = pd.read_pickle(cache)
else:
    df = yf.download(names, start="1994-01-01", end="2005-01-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    old = {}
    for t in names:
        try:
            f = df[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        except KeyError:
            continue
        if len(f) >= 600:
            old[t] = f
    pd.to_pickle(old, cache)
spy = old["SPY"].Close
spy_up = spy > spy.rolling(200).mean()
print("names with 1995-2004 data:", len(old))
for nm, th, reg in (("舊規則 RSI(2)<10", 10, False), ("新規則 RSI(2)<5 + SPY 濾網", 5, True), ("RSI(2)<5 無 SPY 濾網", 5, False)):
    trades, pnl = [], []
    for t, f in old.items():
        c = f.Close
        cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < th)
        if reg:
            cond &= spy_up.reindex(c.index).ffill().fillna(False)
        ts = simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), atr(f).to_numpy(), fee=0.0008, fund=0.05 / 365)
        drift = float(np.log(c).diff().mean())
        for x in ts:
            x["excess"] = x["ret"] - (np.exp(drift * x["hold"]) - 1)
        trades += [x for x in ts if x["t"] >= pd.Timestamp("1995-01-01")]
        pnl.append(daily_pnl(f, ts, gross=True))
    P = book(pnl)
    P = P[P.index >= "1995-01-01"]
    s = stats(trades)
    ex = np.array([x["excess"] for x in trades])
    print(f"{nm}: n={s['n']} win={s['win']:.3f} avg={s['avg']:+.4f} pf={s['pf']:.2f} sharpe={curve_stats(P, 252)['sharpe']:.2f} mdd={curve_stats(P, 252)['mdd']:.3f} "
          f"excess={ex.mean():+.4f} (t {ex.mean() / (ex.std(ddof=1) / np.sqrt(len(ex))):+.1f})")
