"""Trade-plan simulator on daily OHLC: entry at the signal close, then stop / take-profit / trailing stop / signal exit.

Conservative fills: a bar that touches both the stop and the target counts as a stop; a gap through the stop fills at
the open. Costs per side and daily funding (longs pay, shorts receive half) are charged. Every trade is sized so that a
2-ATR move is 1% of capital, the same for every variant, so variants compare on equal footing."""
import math

import numpy as np
import pandas as pd


def atr(f: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def simulate(f: pd.DataFrame, entry: np.ndarray, side: int, exit_sig: np.ndarray, a: np.ndarray, *, sl=None, tp=None,
             part=0.0, be=True, trail=None, max_hold=None, fee=0.0007, fund=0.10 / 365, allow_reentry_same_day=False,
             lim=None, lim_days=3):
    """One position at a time. sl, tp, trail in ATR multiples (tp in R = sl*ATR when sl is set, else in 2 ATR);
    part = fraction closed at tp (the rest rides to the signal/trail exit; 0 = all out at tp); be = stop to entry after tp.
    Returns a list of trades: dict(i, j, side, ret (net, on notional), r (ret / initial risk), hold, why, mfe, mae, w)."""
    o, h, l, c = (f[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    n, out, i = len(c), [], 0
    entries = np.flatnonzero(entry)
    k = 0
    while k < len(entries):
        i = entries[k]
        if not np.isfinite(a[i]) or a[i] <= 0 or i >= n - 1:
            k += 1
            continue
        px, risk, sig_i = c[i], (sl if sl else 2.0) * a[i], i
        if lim is not None:  # a resting limit lim ATR better than the signal close, good for lim_days bars
            want = c[i] - side * lim * a[i]
            fill = next((m for m in range(i + 1, min(n, i + 1 + lim_days)) if (l[m] <= want if side > 0 else h[m] >= want)), None)
            if fill is None:
                out.append({"i": i, "j": i, "side": side, "ret": 0.0, "r": 0.0, "hold": 0, "why": "nofill", "mfe": 0.0, "mae": 0.0,
                            "w": 0.0, "t": f.index[i]})
                k += 1
                continue
            i, px = fill, (min(o[fill], want) if side > 0 else max(o[fill], want))
        stop = px - side * sl * a[sig_i] if sl else None
        target = px + side * tp * risk if tp else None
        left, got, why, hi_ext = 1.0, 0.0, "end", px  # remaining fraction, realized gross return, exit reason, best extreme
        mfe = mae = 0.0
        j, last = i, None
        if lim is not None and stop is not None and ((l[i] <= stop) if side > 0 else (h[i] >= stop)):
            got, left, why = side * (stop / px - 1), 0.0, "stop"  # filled and stopped on the same bar: assume the worst
        while j < n - 1 and left > 0:
            j += 1
            # favourable / adverse extremes of this bar relative to entry
            fav, adv = (h[j], l[j]) if side > 0 else (l[j], h[j])
            mfe, mae = max(mfe, side * (fav / px - 1)), min(mae, side * (adv / px - 1))
            if stop is not None:
                gap = (o[j] <= stop) if side > 0 else (o[j] >= stop)
                hit = (l[j] <= stop) if side > 0 else (h[j] >= stop)
                if gap or hit:
                    fill = o[j] if gap else stop
                    got += left * side * (fill / px - 1)
                    left, why, last = 0.0, ("stop" if stop != px else "be"), fill
                    break
            if target is not None and left > 0:
                hit = (h[j] >= target) if side > 0 else (l[j] <= target)
                if hit:
                    fill = max(o[j], target) if side > 0 else min(o[j], target)
                    q = left if part <= 0 else min(left, part)
                    got += q * side * (fill / px - 1)
                    left -= q
                    target = None
                    if left <= 1e-12:
                        why = "tp"
                        break
                    if be and stop is not None:
                        stop = px if side * (px - stop) > 0 else stop
                    elif be:
                        stop = px
            if trail:
                hi_ext = max(hi_ext, h[j]) if side > 0 else min(hi_ext, l[j])
                t = hi_ext - side * trail * a[j]
                if stop is None or side * (t - stop) > 0:
                    stop = t
            if exit_sig[j]:
                got += left * side * (c[j] / px - 1)
                left, why, last = 0.0, "signal", c[j]
                break
            if max_hold and j - i >= max_hold:
                got += left * side * (c[j] / px - 1)
                left, why, last = 0.0, "time", c[j]
                break
        if left > 0:  # data ended while holding: mark at the last close
            got += left * side * (c[j] / px - 1)
        hold = j - i
        net = got - 2 * fee - (fund if side > 0 else -fund / 2) * hold
        out.append({"i": i, "j": j, "side": side, "ret": net, "r": net / (risk / px), "hold": hold, "why": why,
                    "mfe": mfe, "mae": mae, "w": 0.01 / (2 * a[i] / px), "t": f.index[i], "px": px, "px_exit": last if last is not None else c[j]})
        # next entry: the first signal after this exit
        k = np.searchsorted(entries, j + (0 if allow_reentry_same_day else 1))
    return out


def daily_pnl(f: pd.DataFrame, trades: list, fee=0.0007, gross: bool = False):
    """Mark-to-market daily P&L (fraction of capital) of the trades, each sized by its w. Approximation: the trade's
    realized net return is spread over its holding days in proportion to the close-to-close path, which keeps the
    total exact and the path realistic enough for Sharpe and drawdown."""
    c = f.Close.to_numpy(float)
    pnl, wsum = np.zeros(len(c)), np.zeros(len(c))
    for t in trades:
        i, j = t["i"], t["j"]
        if j <= i:
            continue
        path = t["side"] * (c[i + 1:j + 1] / c[i] - 1)
        steps = np.diff(np.r_[0.0, path])
        # rescale the path so it sums to the realized net (stops, targets and costs differ from close-to-close)
        tot = steps.sum()
        steps = steps + (t["ret"] - tot) / len(steps)
        pnl[i + 1:j + 1] += t["w"] * steps
        wsum[i + 1:j + 1] += t["w"]
    return (pd.Series(pnl, f.index), pd.Series(wsum, f.index)) if gross else pd.Series(pnl, f.index)


def book(pnls: list, cap: float = 1.0) -> pd.Series:
    """Combine per-market (pnl, weight) pairs into one book whose gross notional never exceeds cap x capital."""
    P = pd.concat([p for p, _ in pnls], axis=1).fillna(0.0).sum(axis=1)
    W = pd.concat([w for _, w in pnls], axis=1).fillna(0.0).sum(axis=1)
    return (P / np.maximum(1.0, W / cap)).sort_index()


def stats(trades: list) -> dict:
    if not trades:
        return {"n": 0}
    r = np.array([t["ret"] for t in trades])
    rr = np.array([t["r"] for t in trades])
    win = r > 0
    return {"n": len(r), "win": float(win.mean()), "avg": float(r.mean()), "med": float(np.median(r)), "avg_r": float(rr.mean()),
            "pf": float(r[win].sum() / -r[~win].sum()) if (~win).any() and r[~win].sum() < 0 else float("inf"),
            "hold": float(np.median([t["hold"] for t in trades])), "best": float(r.max()), "worst": float(r.min()),
            "t": float(r.mean() / (r.std(ddof=1) / math.sqrt(len(r)))) if len(r) > 2 and r.std() > 0 else 0.0}


def sharpe(p: pd.Series, ann: int = 365) -> float:
    p = p[p != 0] if (p != 0).any() else p
    return float(p.mean() / p.std() * math.sqrt(ann)) if p.std() > 0 else 0.0


def curve_stats(p: pd.Series, ann: int = 365) -> dict:
    eq = (1 + p).cumprod()
    yrs = max(len(p) / ann, 1e-9)
    return {"sharpe": float(p.mean() / p.std() * math.sqrt(ann)) if p.std() > 0 else 0.0,
            "cagr": float(eq.iloc[-1] ** (1 / yrs) - 1), "mdd": float((eq / eq.cummax() - 1).min())}
