"""R35: how late can a crypto plan still be taken? Plans fire at the 00:00 UTC close; when the radar finds a signal
later (the Mac was asleep, the server down) it enters at the live price with the original stop and exit levels, and
after CRYPTO_FRESH_H = 12 hours the signal only goes to the shadow book. r9 suggested dips lost nothing in 24 hours and
trend entries kept most of their edge, so: every live-rule signal (grades, BTC regime, B dips by the 72-hour limit)
entered k hours after the close, k = 0..23, with the live late rules (trend: skipped once the price is through the stop;
dips: skipped once the price is at the 5-day exit level; a B dip's limit keeps waiting while the price is above it,
filled when the price trades at it, cancelled at the bounce close or after 72 hours). Exits by the daily rules on hourly
candles (the trend stop and the dips' insurance stop intraday). Hourly Yahoo candles of the 20 streamed coins,
2024-10 to 2026-10, by half. Usage: python research/r35_late_window.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import vote  # noqa: E402
from r2_us import rsi  # noqa: E402
from sim import atr  # noqa: E402

D = Path(__file__).parent / "data"
H = pd.read_pickle(D / "crypto_1h.pkl")
DY = pd.read_pickle(D / "crypto.pkl")
FEE, FUND = 0.0007, 0.10 / 365
STOP_ATR, INS_ATR, LIMIT_ATR, LIMIT_H = 1.5, 5.0, 0.5, 72
LAGS = (0, 4, 8, 12, 16, 20, 23)
bc = DY["BTC"].Close
BTC_UP, BTC_VOTE, BTC_R2 = bc > bc.rolling(200).mean(), vote(bc), rsi(bc, 2)


def signals(coin: str, f: pd.DataFrame) -> list:
    """The live rules' signals on daily bars (as plans.crypto_history), one trade at a time judged at lag 0."""
    c = f.Close
    a = atr(f)
    v = vote(c)
    up = BTC_UP.reindex(f.index).ffill().fillna(False)
    bv = BTC_VOTE.reindex(f.index).ffill().fillna(0.0)
    br2 = BTC_R2.reindex(f.index).ffill().fillna(50.0)
    vr = f.Volume / f.Volume.rolling(20).mean().shift(1)
    dd90 = c / c.rolling(90).max() - 1
    sma200, ma5, r2 = c.rolling(200).mean(), c.rolling(5).mean(), rsi(c, 2)
    dip = (c > sma200) & (r2 < 5)
    out = []
    for i in range(201, len(c)):
        gn = int(vr.iloc[i] >= 1.0) + int(dd90.iloc[i] > -0.2) if vr.iloc[i] == vr.iloc[i] else 0
        if v.iloc[i] == 1 and v.iloc[i - 1] != 1 and up.iloc[i] and gn >= 1 and not (gn == 1 and coin != "BTC" and bv.iloc[i] < 0):
            out.append({"i": i, "kind": "trend", "grade": "A" if gn == 2 else "B"})
        elif dip.iloc[i] and not dip.iloc[i - 1] and up.iloc[i]:
            sc = int(vr.iloc[i] < 0.8) + int(c.iloc[i] / sma200.iloc[i] - 1 > 0.3) + int(br2.iloc[i] < 10)
            if sc >= 1:
                out.append({"i": i, "kind": "cdip", "grade": "A" if sc >= 2 else "B"})
    return out


def late_trade(f: pd.DataFrame, h: pd.DataFrame, s: dict, lag: int, cache: dict) -> dict | None:
    """The plan found `lag` hours after its close, by the live late rules. None: not entered (skipped or unfilled)."""
    c, i = f.Close, s["i"]
    a = cache["atr"][i]
    t_close = pd.Timestamp(f.index[i]).tz_localize("UTC") + pd.Timedelta(days=1)  # day i closes at the next midnight UTC
    t_found = t_close + pd.Timedelta(hours=lag)
    hh = h[h.index >= t_found]
    if not len(hh):
        return None
    px_found = float(hh.Open.iloc[0])
    close_px = float(c.iloc[i])
    ma5_be = cache["ma5_be"][i]  # the next close that puts the coin above its 5-day: the dips' exit level
    if s["kind"] == "trend":
        stop = close_px - STOP_ATR * a
        if px_found <= stop:
            return None  # already through the stop
        entry_t, entry = hh.index[0], px_found
    elif s["grade"] == "A":
        if px_found >= ma5_be:
            return None  # the bounce is done
        entry_t, entry = hh.index[0], px_found
    else:  # B: a buy limit 0.5 ATR under the close, good 72 hours, cancelled at the bounce close
        want = close_px - LIMIT_ATR * a
        if px_found <= want:
            entry_t, entry = hh.index[0], px_found  # under it already: bought now
        else:
            w = hh[hh.index < t_close + pd.Timedelta(hours=LIMIT_H)]
            entry_t = entry = None
            for t, row in w.iterrows():
                if t.hour == 0 and t > t_close:  # a daily close just passed: the bounce cancels the order
                    d = f.index.get_indexer([(t - pd.Timedelta(days=1)).tz_localize(None).normalize()])[0]
                    if d >= 0 and c.iloc[d] > cache["ma5"][d]:
                        break
                if row.Low <= want:
                    entry_t, entry = t, min(float(row.Open), want)
                    break
            if entry is None:
                return None
    stop = close_px - STOP_ATR * a if s["kind"] == "trend" else entry - INS_ATR * a
    # walk the hours from the entry: intraday stop, the daily exit rule at each midnight
    for t, row in h[h.index > entry_t].iterrows():
        if row.Low <= stop:
            px = min(float(row.Open), stop)
            return {"ret": px / entry - 1 - 2 * FEE - FUND * (t - entry_t).total_seconds() / 86400, "why": "stop", "t1": t}
        if t.hour == 0:
            d = f.index.get_indexer([(t - pd.Timedelta(days=1)).tz_localize(None).normalize()])[0]
            if d < 0 or d <= i:
                continue
            px = float(c.iloc[d])
            if s["kind"] == "trend" and cache["vote"][d] < 1:
                return {"ret": px / entry - 1 - 2 * FEE - FUND * (t - entry_t).total_seconds() / 86400, "why": "signal", "t1": t}
            if s["kind"] == "cdip" and (px > cache["ma5"][d] or d - i >= 10):
                return {"ret": px / entry - 1 - 2 * FEE - FUND * (t - entry_t).total_seconds() / 86400, "why": "signal", "t1": t}
    return None  # still open at the data end: left out (same for every lag)


def run(H: dict, DY: dict, split: str, label: str) -> pd.DataFrame:
    rows = []
    for coin, h in H.items():
        f = DY.get(coin)
        if f is None or coin == "BTC" and label != "streamed 20":
            continue
        h = h.tz_convert("UTC") if h.index.tz is not None else h.tz_localize("UTC")
        c = f.Close
        cache = {"atr": atr(f).to_numpy(), "ma5": c.rolling(5).mean().to_numpy(), "vote": vote(c).to_numpy(),
                 "ma5_be": (5 * c.rolling(4).mean()).to_numpy()}  # x > (x + last 4) / 5  <=>  x > mean of the last 4
        busy = None  # one plan per market: a signal while the last one is still open is not a new plan
        for s in signals(coin, f):
            t_sig = pd.Timestamp(f.index[s["i"]]).tz_localize("UTC")
            if t_sig < h.index[0] + pd.Timedelta(days=1) or (busy is not None and t_sig + pd.Timedelta(days=1) <= busy):
                continue
            for lag in LAGS:
                r = late_trade(f, h, s, lag, cache)
                if lag == 0:
                    if r is None and s["grade"] != "B":
                        break  # an A plan still open at the data end (or no hourly data): drop the signal
                    busy = r["t1"] if r else t_sig + pd.Timedelta(days=1)
                rows.append({"set": label, "coin": coin, "t": t_sig, "kind": f"{s['kind']}{s['grade']}", "lag": lag,
                             "entered": r is not None, "ret": r["ret"] if r else 0.0})
    T = pd.DataFrame(rows)
    T["half"] = np.where(T["t"] < pd.Timestamp(split, tz="UTC"), "1st half", "2nd half")
    return T


if __name__ == "__main__":
    T = run(H, DY, "2025-10-26", "streamed 20")
    X1, XD = D / "pionex_extra_1h.pkl", D / "pionex_extra_1d.pkl"
    if X1.exists():
        T = pd.concat([T, run(pd.read_pickle(X1), pd.read_pickle(XD), "2026-03-18", "other 20 (Pionex)")])
    pd.set_option("display.width", 220)
    print("per signal (a skipped or unfilled plan counts 0), by entry lag in hours after the 00:00 UTC close")
    P_ = T.pivot_table(index=["kind", "set", "half"], columns="lag", values="ret", aggfunc="mean")
    N_ = T[T.lag == 0].groupby(["kind", "set", "half"]).size().rename("n")
    E_ = T[T.lag == 23].groupby(["kind", "set", "half"]).entered.mean().rename("entered@23")
    print(pd.concat([N_, E_, P_.round(4)], axis=1).to_string())
    A_ = T.pivot_table(index=["kind", "set"], columns="lag", values="ret", aggfunc="mean")
    print("\nboth halves together:")
    print(pd.concat([T[T.lag == 0].groupby(["kind", "set"]).size().rename("n"), A_.round(4)], axis=1).to_string())
