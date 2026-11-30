"""Paper account for the 趨勢動能前五 strategy, filled against live Pionex order books.

Public market data only (no API key). Buys walk the asks and sells walk the bids, never more than BAND past the best
quote, plus the 0.05% fee. Whatever the book cannot absorb waits for the next pass, the way a trader works an order
when the market makers are away (weekends, thin tokens), instead of printing a price nobody would have filled."""
import json
import math
import os
import shutil
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import engine as E

ET = ZoneInfo("America/New_York")
FILE = Path(__file__).parent.parent / "data" / "paper.json"
API = "https://api.pionex.com/api/v1"
BAND = 0.003  # take liquidity within 0.3% of the best quote; wider books wait
MARK_EVERY = 1800  # seconds between equity snapshots
SYM = {t: f"{x}_USDT" for t, x in E.TOKENS.items()}  # underlying -> Pionex spot symbol
LOCK = threading.RLock()
num = E.num


# ---------------------------------------------------------------- Pionex public API
def _get(path: str):
    req = urllib.request.Request(API + path, headers={"User-Agent": "quant-desk"})
    with urllib.request.urlopen(req, timeout=10) as r:
        d = json.loads(r.read())
    if not d.get("result"):
        raise RuntimeError(f"Pionex 回應錯誤：{d.get('message') or d.get('code')}")
    return d["data"]


def quotes(stats=False) -> dict:
    """Best bid/ask for our tokens (one request), plus 24h dollar volume when asked."""
    t0 = time.time()
    bt = {x["symbol"]: x for x in _get("/market/bookTickers?type=SPOT")["tickers"]}
    vol = {x["symbol"]: float(x["amount"]) for x in _get("/market/tickers?type=SPOT")["tickers"]} if stats else {}
    out = {}
    for s in SYM.values():
        if (b := bt.get(s)) and float(b["bidPrice"]) > 0 and float(b["askPrice"]) > 0:
            bid, ask = float(b["bidPrice"]), float(b["askPrice"])
            out[s] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": (ask - bid) / ((ask + bid) / 2),
                      "bid_size": float(b["bidSize"]), "ask_size": float(b["askSize"]), "vol24": vol.get(s)}
    out["_ms"] = round((time.time() - t0) * 1000)
    return out


def depth(sym: str, n=20):
    d = _get(f"/market/depth?symbol={sym}&limit={n}")
    levels = lambda k: [(float(p), float(q)) for p, q in d[k]]
    return levels("bids"), levels("asks")


@lru_cache(maxsize=1)
def decimals() -> dict:
    """Quantity precision per symbol, e.g. SPYX trades in steps of 0.0001."""
    return {x["symbol"]: int(x["basePrecision"]) for x in _get("/common/symbols")["symbols"] if x["symbol"] in SYM.values()}


def _floor(x: float, d: int) -> float:
    return math.floor(x * 10 ** d + 1e-9) / 10 ** d


# ---------------------------------------------------------------- state file
def load():
    with LOCK:
        try:
            return json.loads(FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None  # a corrupt file raises instead, so it is never overwritten


def save(st: dict):
    with LOCK:
        FILE.parent.mkdir(exist_ok=True)
        if FILE.exists():
            shutil.copy2(FILE, FILE.with_name(FILE.name + ".bak"))
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)


# ---------------------------------------------------------------- strategy -> orders -> fills
def signal(C: pd.DataFrame) -> dict:
    """Scores, ranks and targets from the last bar of C (underlying closes)."""
    S = E.momentum(C).iloc[-1]
    tg = E.mom_targets(S)
    rank = S.dropna().rank(ascending=False)
    rows = [{"t": t, "token": E.TOKENS[t], "name": E.NAMES.get(t, ""), "score": num(S[t]), "w": tg.get(t, 0.0),
             "rank": int(rank[t]) if t in rank else None,
             "rets": [num(C[t].iloc[-1] / C[t].iloc[-1 - n] - 1) if len(C[t].dropna()) > n else None for n in E.MOM_LB]}
            for t in C.columns]
    rows.sort(key=lambda r: r["rank"] or 99)
    return {"date": C.index[-1].strftime("%Y-%m-%d"), "targets": tg, "rows": rows}


def _mid(st: dict, q: dict, s: str) -> float:
    return q[s]["mid"] if s in q else st["cost"].get(s, 0.0)  # no quote: value at cost rather than at zero


def equity(st: dict, q: dict) -> float:
    return st["cash"] + sum(n * _mid(st, q, s) for s, n in st["pos"].items())


def _rebalance(st: dict, C: pd.DataFrame, q: dict, why: str, now: datetime) -> bool:
    need = set(st["pos"]) | {SYM[t] for t in E.mom_targets(E.momentum(C).iloc[-1])}
    if not need <= set(q):
        return False  # a quote is missing; try again on the next pass rather than size orders blind
    sig = signal(C)
    st["signal"], st["last_sig"] = sig, sig["date"]
    tg = {SYM[t]: w for t, w in sig["targets"].items()}
    orders = E.plan_orders(st["pos"], {s: q[s]["mid"] for s in need}, st["cash"], tg)
    st["pending"] = [{**o, "why": why, "created": now.isoformat(timespec="seconds")} for o in orders]
    st["history"].append({"t": now.isoformat(timespec="seconds"), "sig": sig["date"], "why": why,
                          "targets": list(sig["targets"])})
    return True


def _execute(st: dict, q: dict, now: datetime):
    dec, left = decimals(), []
    for o in st["pending"]:  # sells are first in the list, so buys see the freed cash
        s = o["token"]
        if s not in q or q[s]["spread"] > BAND:
            left.append({**o, "wait": "價差過大，等造市商回來報價"})
            continue
        bids, asks = depth(s)
        if not (bids and asks):
            left.append({**o, "wait": "盤口是空的，等待流動性"})
            continue
        if o["side"] == "SELL":
            lv = [x for x in bids if x[0] >= bids[0][0] * (1 - BAND)]
            got, px = E.walk_book(lv, min(o["qty"], st["pos"].get(s, 0.0)))
        else:
            lv = [x for x in asks if x[0] <= asks[0][0] * (1 + BAND)]
            got, px = E.walk_book(lv, min(o["usd"], st["cash"] / (1 + E.FEE)) / asks[0][0])
            if px and got * px * (1 + E.FEE) > st["cash"]:
                got = st["cash"] / (px * (1 + E.FEE))
        got = _floor(got, dec.get(s, 4))
        if got * px < 10:  # Pionex minimum order is 10 USDT
            left.append({**o, "wait": "盤口深度不足，等待流動性"})
            continue
        fee, mid = got * px * E.FEE, q[s]["mid"]
        if o["side"] == "BUY":
            n0 = st["pos"].get(s, 0.0)
            st["cost"][s] = (st["cost"].get(s, 0.0) * n0 + got * px) / (n0 + got)
            st["pos"][s] = n0 + got
            st["cash"] -= got * px + fee
            rest = o["usd"] - got * px
            if rest >= 10 and st["cash"] >= 10:  # out of cash means fees ate the last few dollars: the order is done
                left.append({**o, "usd": rest, "wait": "部分成交，剩餘等待流動性"})
        else:
            st["pos"][s] -= got
            st["cash"] += got * px - fee
            if st["pos"][s] * mid < 1:  # dust
                st["pos"].pop(s)
                st["cost"].pop(s, None)
            elif o["qty"] - got > 0 and (o["qty"] - got) * mid >= 10:
                left.append({**o, "qty": o["qty"] - got, "wait": "部分成交，剩餘等待流動性"})
        dm = (bids[0][0] + asks[0][0]) / 2  # slippage against the book we filled on
        st["fills"].append({"t": now.isoformat(timespec="seconds"), "token": s, "side": o["side"], "qty": got,
                            "px": px, "mid": dm, "fee": fee, "why": o["why"],
                            "slip_bp": (px / dm - 1) * 1e4 * (1 if o["side"] == "BUY" else -1)})
    st["pending"] = left


def _mark(st: dict, q: dict, now: datetime, force=False):
    last = st["marks"][-1]["t"] if st["marks"] else None
    if force or not last or (now - datetime.fromisoformat(last)).total_seconds() >= MARK_EVERY:
        spy = q.get(SYM["SPY"], {}).get("mid")
        st["marks"].append({"t": now.isoformat(timespec="seconds"), "eq": round(equity(st, q), 2), "spy": spy})
        st["marks"] = st["marks"][-20000:]


def _complete(C: pd.DataFrame) -> bool:
    return C is not None and set(SYM) <= set(C.columns) and len(C) > max(E.MOM_LB)


def start(capital: float, closes_fn, now=None) -> dict:
    now = now or datetime.now(ET)
    C = closes_fn()
    if not _complete(C):
        raise RuntimeError("Yahoo 行情不完整，暫時無法計算訊號，請稍後再試")
    C = C[C.index < pd.Timestamp(now.date())]  # completed sessions only
    q = quotes()
    if SYM["SPY"] not in q:
        raise RuntimeError("取不到 Pionex 報價，請稍後再試")
    st = {"v": 1, "inception": now.isoformat(timespec="seconds"), "capital": capital, "cash": capital, "pos": {},
          "cost": {}, "pending": [], "fills": [], "marks": [], "history": [], "last_sig": "", "spy0": q[SYM["SPY"]]["mid"]}
    with LOCK:
        if not _rebalance(st, C, q, "開始模擬：用最新收盤訊號建倉", now):
            raise RuntimeError("部分代幣暫時沒有報價，請稍後再試")
        _execute(st, q, now)
        _mark(st, q, now, force=True)
        save(st)
    return st


def tick(closes_fn, now=None):
    """One pass of the trading loop: new month -> new targets; then work pending orders; then snapshot equity."""
    with LOCK:
        st = load()
        if not st:
            return
        now = now or datetime.now(ET)
        q = quotes()
        try:
            C = closes_fn()
        except Exception:
            C = None  # a Yahoo hiccup must not stop order working or equity marks
        if _complete(C):
            done = C[C.index < pd.Timestamp(now.year, now.month, 1)]  # bars of completed months only
            if len(done) > max(E.MOM_LB) and done.index[-1].strftime("%Y-%m-%d") > st["last_sig"]:
                _rebalance(st, done, q, f"{done.index[-1]:%Y-%m} 月底調倉", now)
        if st["pending"]:
            _execute(st, q, now)
        _mark(st, q, now)
        save(st)


# ---------------------------------------------------------------- read model for the page
def next_rebalance(now: datetime):
    """Last weekday of the month. ponytail: exchange holidays not modelled (a holiday just shifts it a day)."""
    d = pd.Timestamp(now.year, now.month, 1) + pd.offsets.MonthEnd(0)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.date()


def view(closes_fn) -> dict:
    now = datetime.now(ET)
    q = quotes(stats=True)
    C = closes_fn()
    ok = _complete(C)
    last = {t: float(C[t].dropna().iloc[-1]) for t in C if t != "GLD"} if ok else {}  # PAXG is 1 oz, GLD is not
    tokens = [{"t": t, "token": s, "name": E.NAMES.get(t, ""), **{k: q[s][k] for k in ("bid", "ask", "spread", "vol24")},
               "under": num(last.get(t), 2), "prem_bp": num((q[s]["mid"] / last[t] - 1) * 1e4, 1) if t in last else None}
              for t, s in SYM.items() if s in q]
    out = {"started": False, "tokens": tokens, "latency_ms": q["_ms"], "now": now.isoformat(timespec="seconds"),
           "next_rebalance": next_rebalance(now).isoformat(),
           "preview": signal(C[C.index < pd.Timestamp(now.date())]) if ok else None}
    st = load()
    if not st:
        return out
    eq = equity(st, q)
    spy = q.get(SYM["SPY"], {}).get("mid")
    rows = []
    for s, n in sorted(st["pos"].items(), key=lambda kv: -kv[1] * _mid(st, q, kv[0])):
        m, c = _mid(st, q, s), st["cost"].get(s, 0.0)
        t = next(k for k, v in SYM.items() if v == s)
        rows.append({"t": t, "token": s, "name": E.NAMES.get(t, ""), "qty": n, "cost": c, "mid": m, "value": n * m,
                     "w": n * m / eq, "pnl": (m - c) * n, "pnl_pct": m / c - 1 if c else None,
                     "spread": q.get(s, {}).get("spread")})
    eqs = pd.Series([st["capital"]] + [x["eq"] for x in st["marks"]] + [eq])  # fees from the start count as drawdown
    curve = st["marks"] + [{"t": now.isoformat(timespec="seconds"), "eq": round(eq, 2), "spy": spy}]
    return {**out, "started": True, "inception": st["inception"], "capital": st["capital"], "equity": eq,
            "cash": st["cash"], "total": eq / st["capital"] - 1, "bench": spy / st["spy0"] - 1 if spy else None,
            "mdd": float((eqs / eqs.cummax() - 1).min()), "positions": rows, "pending": st["pending"],
            "fills": st["fills"][::-1][:200], "fees": sum(f["fee"] for f in st["fills"]), "signal": st.get("signal"),
            "history": st["history"][::-1], "curve": {"t": [x["t"] for x in curve], "eq": [x["eq"] / st["capital"] for x in curve],
                                                      "spy": [x["spy"] / st["spy0"] if x["spy"] else None for x in curve]}}
