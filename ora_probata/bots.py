"""策略機器人: BTC, LITE and MU each run their own researched rule (engine.BOTS) on a Pionex perpetual, paper-traded.

Same fill model as paper.py (walk the live book within BAND, taker fee), plus what perps add: shorts, and funding paid
or received at every real Pionex funding print. One state file per bot: data/bot-<id>.json."""
import json
import math
import os
import shutil
import threading
import time
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import engine as E
from . import paper as P

DIR = Path(__file__).parent.parent / "data"
FEE = 0.0005  # Pionex perp taker fee
DRIFT = 0.10  # resize only when exposure is off target by more than 10% of equity
MIN_USD = 5.0
LOCK = threading.RLock()
num = E.num


# ---------------------------------------------------------------- Pionex perp data
def quotes() -> dict:
    bt = {x["symbol"]: x for x in P._get("/market/bookTickers?type=PERP")["tickers"]}
    out = {}
    for cfg in E.BOTS.values():
        if (b := bt.get(cfg["symbol"])) and float(b["bidPrice"]) > 0 and float(b["askPrice"]) > 0:
            bid, ask = float(b["bidPrice"]), float(b["askPrice"])
            out[cfg["symbol"]] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": (ask - bid) / ((ask + bid) / 2)}
    return out


@lru_cache(maxsize=1)
def decimals() -> dict:
    syms = {c["symbol"] for c in E.BOTS.values()}
    return {x["symbol"]: int(x["basePrecision"]) for x in P._get("/common/symbols?type=PERP")["symbols"] if x["symbol"] in syms}


def recent_funding(sym: str) -> list:
    return P._get(f"/market/fundingRates?symbol={sym}&limit=30")["rates"]


@lru_cache(maxsize=8)
def funding_history(sym: str, day: str) -> pd.Series:
    """Every funding print since the perp listed (100 per page). Cached per day."""
    rows, end = [], None
    for _ in range(60):
        r = P._get(f"/market/fundingRates?symbol={sym}&limit=100" + (f"&endTime={end}" if end else ""))["rates"]
        new = [x for x in r if not rows or x["fundingTime"] < rows[-1]["fundingTime"]]
        if not new:
            break
        rows += new
        end = min(x["fundingTime"] for x in r) - 1
        time.sleep(0.12)  # stay well under the 10 requests/second limit
    return pd.Series({pd.Timestamp(x["fundingTime"], unit="ms", tz="UTC"): float(x["fundingRate"]) for x in rows}).sort_index()


# ---------------------------------------------------------------- state
def _file(b: str) -> Path:
    return DIR / f"bot-{b}.json"


def load(b: str):
    with LOCK:
        try:
            return json.loads(_file(b).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None


def save(b: str, st: dict):
    with LOCK:
        DIR.mkdir(exist_ok=True)
        f = _file(b)
        if f.exists():
            shutil.copy2(f, f.with_name(f.name + ".bak"))
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, f)


def equity(st: dict, mid: float) -> float:
    return st["cash"] + st["qty"] * mid  # shorts carry negative qty, so this is right both ways


# ---------------------------------------------------------------- the loop
def completed(c: pd.Series, session: str, now: datetime) -> pd.Series:
    """Daily bars that are final: crypto days end at 00:00 UTC, US stocks after 16:10 New York (Yahoo has the close by then)."""
    if session == "utc":
        return c[c.index < pd.Timestamp(now.astimezone(ZoneInfo("UTC")).date())]
    t = now.astimezone(P.ET)
    cut = pd.Timestamp(t.date()) + pd.Timedelta(days=1 if t.hour * 60 + t.minute >= 970 else 0)
    return c[c.index < cut]


def _decide(b: str, st: dict, done: pd.Series, mid: float, now: datetime):
    cfg = E.BOTS[b]
    tgt = float(cfg["rule"](done).iloc[-1])
    st["last_bar"], st["target"], st["reading"] = done.index[-1].strftime("%Y-%m-%d"), tgt, E.bot_reading(b, done)
    eq = equity(st, mid)
    st["pending"] = []  # a new close supersedes any order still waiting from the previous one
    delta = tgt * eq / mid - st["qty"]
    flip = (tgt == 0 and st["qty"] != 0) or (tgt * st["qty"] < 0) or (st["qty"] == 0 and tgt != 0)
    if abs(delta) * mid >= MIN_USD and (flip or abs(delta) * mid > DRIFT * eq):
        why = f"{st['last_bar']} 收盤訊號：目標 {tgt:+.2f} 倍"
        st["pending"] = [{"side": "BUY" if delta > 0 else "SELL", "qty": abs(delta), "why": why, "created": now.isoformat(timespec="seconds")}]
    st["history"].append({"t": now.isoformat(timespec="seconds"), "bar": st["last_bar"], "target": tgt})
    st["history"] = st["history"][-500:]


def _fill(st: dict, signed: float, px: float, fee: float):
    """Book a fill: average price on adds, realized P&L on reductions and flips."""
    q0, a0 = st["qty"], st["avg"]
    q1 = q0 + signed
    if q0 == 0 or (q0 > 0) == (signed > 0):
        st["avg"] = (abs(q0) * a0 + abs(signed) * px) / abs(q1)
    else:
        closed = min(abs(signed), abs(q0))
        st["realized"] += closed * (px - a0) * (1 if q0 > 0 else -1)
        st["avg"] = px if abs(signed) > abs(q0) else (a0 if q1 else 0.0)
    st["qty"] = q1 if abs(q1) > 1e-12 else 0.0
    st["cash"] -= signed * px + fee
    st["fees"] += fee


def _execute(st: dict, q: dict, now: datetime):
    s, left = st["symbol"], []
    step = 10 ** -decimals().get(s, 2)
    for o in st["pending"]:
        if o["qty"] < step:
            continue  # smaller than the exchange's minimum size: nothing left to trade
        qt = q.get(s)
        if not qt or qt["spread"] > P.BAND:
            left.append({**o, "wait": "價差過大，等造市商回來報價"})
            continue
        bids, asks = P.depth(s)
        if not (bids and asks):
            left.append({**o, "wait": "盤口是空的，等待流動性"})
            continue
        if o["side"] == "BUY":
            lv = [x for x in asks if x[0] <= asks[0][0] * (1 + P.BAND)]
        else:
            lv = [x for x in bids if x[0] >= bids[0][0] * (1 - P.BAND)]
        got, px = E.walk_book(lv, o["qty"])
        got = P._floor(got, decimals().get(s, 2))
        if got * px < MIN_USD:
            left.append({**o, "wait": "盤口深度不足，等待流動性"})
            continue
        fee = got * px * FEE
        _fill(st, got if o["side"] == "BUY" else -got, px, fee)
        dm = (bids[0][0] + asks[0][0]) / 2  # slippage against the book we filled on
        st["fills"].append({"t": now.isoformat(timespec="seconds"), "side": o["side"], "qty": got, "px": px, "mid": dm,
                            "fee": fee, "why": o["why"], "pos": st["qty"],
                            "slip_bp": (px / dm - 1) * 1e4 * (1 if o["side"] == "BUY" else -1)})
        rest = o["qty"] - got
        if rest >= step and rest * px >= MIN_USD:  # rounding dust below one size step is dropped, not left waiting
            left.append({**o, "qty": rest, "wait": "部分成交，剩餘等待流動性"})
    st["pending"] = left


def _funding(st: dict, mid: float):
    """Apply every Pionex funding print since the last pass: longs pay a positive rate, shorts receive it."""
    rates = sorted((r for r in recent_funding(st["symbol"]) if r["fundingTime"] > st["fund_t"]), key=lambda r: r["fundingTime"])
    for r in rates:
        pay = st["qty"] * mid * float(r["fundingRate"])  # ponytail: settled at the current mid, not the mark at print time
        st["cash"] -= pay
        st["funding"] += pay
        st["fund_t"] = r["fundingTime"]


def _mark(st: dict, mid: float, now: datetime, force=False):
    last = st["marks"][-1]["t"] if st["marks"] else None
    if force or not last or (now - datetime.fromisoformat(last)).total_seconds() >= P.MARK_EVERY:
        st["marks"].append({"t": now.isoformat(timespec="seconds"), "eq": round(equity(st, mid), 2), "px": mid})
        st["marks"] = st["marks"][-20000:]


def start(b: str, capital: float, closes_fn, now=None) -> dict:
    now = now or datetime.now(P.ET)
    cfg = E.BOTS[b]
    c = closes_fn(cfg["data"])
    if c is None or len(c) < 220:
        raise RuntimeError(f"{cfg['data']} 的歷史行情不足，暫時無法啟動")
    q = quotes()
    if cfg["symbol"] not in q:
        raise RuntimeError("取不到 Pionex 合約報價，請稍後再試")
    mid = q[cfg["symbol"]]["mid"]
    st = {"v": 1, "bot": b, "symbol": cfg["symbol"], "inception": now.isoformat(timespec="seconds"), "capital": capital,
          "cash": capital, "qty": 0.0, "avg": 0.0, "realized": 0.0, "fees": 0.0, "funding": 0.0, "fund_t": int(time.time() * 1000),
          "last_bar": "", "target": 0.0, "pending": [], "fills": [], "marks": [], "history": [], "px0": mid}
    with LOCK:
        _decide(b, st, completed(c, cfg["session"], now), mid, now)
        _execute(st, q, now)
        _mark(st, mid, now, force=True)
        save(b, st)
    return st


def tick(closes_fn, now=None):
    now = now or datetime.now(P.ET)
    live = [b for b in E.BOTS if _file(b).exists()]
    if not live:
        return
    q = quotes()
    for b in live:
        cfg = E.BOTS[b]
        with LOCK:
            st = load(b)
            if not st or cfg["symbol"] not in q:
                continue
            mid = q[cfg["symbol"]]["mid"]
            if st["qty"]:
                _funding(st, mid)
            else:
                st["fund_t"] = int(time.time() * 1000)  # flat: nothing to pay, skip prints that pass while flat
            try:
                c = closes_fn(cfg["data"])
            except Exception:
                c = None  # a Yahoo hiccup must not stop order working, funding or marks
            if c is not None and len(c) >= 220:
                done = completed(c, cfg["session"], now)
                if done.index[-1].strftime("%Y-%m-%d") > st["last_bar"]:
                    _decide(b, st, done, mid, now)
            if st["pending"]:
                _execute(st, q, now)
            _mark(st, mid, now)
            save(b, st)


# ---------------------------------------------------------------- read model
def view() -> dict:
    q = quotes()
    out = []
    for b, cfg in E.BOTS.items():
        st = load(b)
        row = {"id": b, "name": cfg["name"], "desc": cfg["desc"], "symbol": cfg["symbol"], "data": cfg["data"],
               "research": E.BOT_RESEARCH[b], "quote": q.get(cfg["symbol"]), "started": bool(st)}
        if st:
            mid = q.get(cfg["symbol"], {}).get("mid") or (st["marks"][-1]["px"] if st["marks"] else st["px0"])
            eq = equity(st, mid)
            eqs = pd.Series([st["capital"]] + [m["eq"] for m in st["marks"]] + [eq])
            curve = st["marks"] + [{"t": datetime.now(P.ET).isoformat(timespec="seconds"), "eq": round(eq, 2), "px": mid}]
            row.update(inception=st["inception"], capital=st["capital"], equity=eq, total=eq / st["capital"] - 1, cash=st["cash"],
                       hold=mid / st["px0"] - 1, mdd=float((eqs / eqs.cummax() - 1).min()), qty=st["qty"], avg=st["avg"],
                       expo=st["qty"] * mid / eq if eq else 0.0, unreal=(mid - st["avg"]) * st["qty"] if st["qty"] else 0.0,
                       realized=st["realized"], fees=st["fees"], funding=st["funding"], target=st["target"], last_bar=st["last_bar"],
                       reading=st.get("reading"), pending=st["pending"], fills=st["fills"][::-1][:100],
                       curve={"t": [m["t"] for m in curve], "eq": [m["eq"] / st["capital"] for m in curve], "px": [m["px"] / st["px0"] for m in curve]})
        out.append(row)
    return {"bots": out, "now": datetime.now(P.ET).isoformat(timespec="seconds")}
