"""Spot grid bot simulator (Pionex style) on OHLC bars.

Arithmetic grid: N intervals between L and U (levels g_0..g_N). The bot always has a sell order on every level above
the last fill and a buy order on every level below it: price falling through a level buys one unit there, rising
through a level sells one unit there. Below L it holds N units; above U it holds none. Each bar's path is O -> L -> H -> C
when it closed up, O -> H -> L -> C when it closed down. Fee per fill as a fraction of the fill value."""
import math

import numpy as np


def run_grid(o, h, l, c, lo: float, hi: float, n: int, fee: float = 0.0005):
    """One grid started at o[0]. Returns dict(ret: equity / capital - 1 at the last close, hold: buy-and-hold return,
    fills, cycles (completed buy->sell pairs), out_lo / out_hi (fraction of bars ending outside the range), path)."""
    g = np.linspace(lo, hi, n + 1)
    p0 = o[0]
    k = int(np.clip(np.searchsorted(g, p0, side="right") - 1, 0, n))  # last level at or below the start price
    units = n - k  # one unit for every sell order above
    cash = float(g[:k].sum())  # one unit's worth for every buy order below
    capital = cash + units * p0 * (1 + fee)  # the units above are bought at the start price
    fills = cycles = 0
    out_lo = out_hi = 0
    eq = np.empty(len(c))
    for t in range(len(c)):
        pts = (o[t], l[t], h[t], c[t]) if c[t] >= o[t] else (o[t], h[t], l[t], c[t])
        for p in pts:
            while k > 0 and p <= g[k - 1]:  # buy one unit at the next level down
                k -= 1
                cash -= g[k] * (1 + fee)
                units += 1
                fills += 1
            while k < n and p >= g[k + 1]:  # sell one unit at the next level up
                k += 1
                cash += g[k] * (1 - fee)
                units -= 1
                fills += 1
                cycles += 1
        eq[t] = cash + units * c[t]
        out_lo += c[t] < lo
        out_hi += c[t] > hi
    return {"ret": eq[-1] / capital - 1, "hold": c[-1] / p0 - 1, "fills": fills, "cycles": cycles,
            "out_lo": out_lo / len(c), "out_hi": out_hi / len(c), "path": eq / capital - 1, "capital": capital}


def spacing_ok(lo: float, hi: float, n: int, fee: float = 0.0005) -> bool:
    """Each grid step must clear two fees with room to spare."""
    return (hi - lo) / n / ((hi + lo) / 2) > 4 * fee


if __name__ == "__main__":
    # sanity: a price oscillating between 98 and 102 earns cycles; a straight fall loses like holding the lower half
    t = np.arange(400)
    px = 100 + 2 * np.sin(t / 3)
    r = run_grid(px, px + 0.01, px - 0.01, px, 95, 105, 10)
    assert r["cycles"] > 50 and r["ret"] > 0.05, r
    down = np.linspace(100, 80, 400)
    r = run_grid(down, down, down, down, 90, 110, 10)
    assert r["ret"] < 0 and r["out_lo"] > 0.4, r
    print("grid ok", round(float(r["ret"]), 4))
