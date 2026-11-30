"""多策略組合: one paper account running US momentum (Pionex spot tokens) + crypto trend (Pionex perps) at FUND["lev"].

Spot legs are bought with cash; cash below zero is borrowing and pays FUND["fin"] a year. Perp legs are margin positions:
their unrealized P&L counts in equity, and they pay or receive every real Pionex funding print. Fills walk the live book
within paper.BAND; whatever the book cannot absorb waits for the next pass. State: data/fund.json."""
import json
import os
import shutil
import threading
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import engine as E
from . import paper as P

FILE = Path(__file__).parent.parent / "data" / "fund.json"
LOCK = threading.RLock()
UTC = ZoneInfo("UTC")
FEE = 0.0005  # Pionex spot and perp taker fee
BAND = 0.25  # daily crypto pass: resize a leg only when it is off target by more than 25% of the target, or crosses zero
MIN_USD = 10.0
SPOT = {t: f"{x}_USDT" for t, x in E.TOKENS.items()}
PERP = {c: f"{c}_USDT_PERP" for c in E.CRYPTO}
YF = {c: f"{c}-USD" for c in E.CRYPTO}
num = E.num


# ---------------------------------------------------------------- Pionex data
def quotes() -> dict:
    out = {}
    for typ, syms in (("SPOT", set(SPOT.values())), ("PERP", set(PERP.values()))):
        for x in P._get(f"/market/bookTickers?type={typ}")["tickers"]:
            if x["symbol"] in syms and float(x["bidPrice"]) > 0 and float(x["askPrice"]) > 0:
                bid, ask = float(x["bidPrice"]), float(x["askPrice"])
                out[x["symbol"]] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": (ask - bid) / ((ask + bid) / 2)}
    return out


def next_funding() -> dict:
    """Next funding time for every perp in one request."""
    want = set(PERP.values())
    return {x["symbol"]: int(x["nextFundingTime"]) for x in P._get("/market/indexes")["indexes"] if x["symbol"] in want}


@lru_cache(maxsize=1)
def decimals() -> dict:
    want = set(SPOT.values()) | set(PERP.values())
    d = {x["symbol"]: int(x["basePrecision"]) for x in P._get("/common/symbols")["symbols"] if x["symbol"] in want}
    return d | {x["symbol"]: int(x["basePrecision"]) for x in P._get("/common/symbols?type=PERP")["symbols"] if x["symbol"] in want}


# ---------------------------------------------------------------- state
def load():
    with LOCK:
        try:
            return json.loads(FILE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None


def save(st: dict):
    with LOCK:
        FILE.parent.mkdir(exist_ok=True)
        if FILE.exists():
            shutil.copy2(FILE, FILE.with_name(FILE.name + ".bak"))
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, FILE)


def _mid(q: dict, s: str, leg: dict) -> float:
    return q[s]["mid"] if s in q else leg["avg"]  # no quote: carry the leg at cost rather than at zero


def equity(st: dict, q: dict) -> float:
    e = st["cash"] + sum(p["qty"] * _mid(q, s, p) for s, p in st["spot"].items())
    return e + sum(p["qty"] * (_mid(q, s, p) - p["avg"]) for s, p in st["perp"].items())


def exposure(st: dict, q: dict) -> tuple:
    legs = [p["qty"] * _mid(q, s, p) for s, p in list(st["spot"].items()) + list(st["perp"].items())]
    return sum(abs(x) for x in legs), sum(legs)


# ---------------------------------------------------------------- signals -> targets -> orders
def us_targets(C: pd.DataFrame) -> dict:
    return {SPOT[t]: E.FUND["lev"] * E.FUND["w_us"] * w for t, w in E.mom_targets(E.momentum(C).iloc[-1]).items()}


def crypto_targets(C: pd.DataFrame) -> dict:
    w = E.crypto_weights(C).iloc[-1]
    return {PERP[c]: E.FUND["lev"] * E.FUND["w_crypto"] * float(w[c]) for c in E.CRYPTO if c in w and abs(w[c]) > 1e-9}


def _orders(st: dict, q: dict, syms, band: float) -> list:
    eq = equity(st, q)
    out = []
    for s in syms:
        if s not in q:
            continue
        mid, perp = q[s]["mid"], s.endswith("_PERP")
        tgt = st["targets"].get(s, 0.0) * eq / mid
        cur = (st["perp"] if perp else st["spot"]).get(s, {}).get("qty", 0.0)
        d = tgt - cur
        if abs(d) * mid < MIN_USD:
            continue
        if (tgt == 0) != (cur == 0) or tgt * cur < 0 or abs(d) > band * abs(tgt):
            out.append({"sym": s, "side": "BUY" if d > 0 else "SELL", "qty": abs(d)})
    return out


def _plan(st: dict, q: dict, syms, band: float, why: str, now: datetime):
    """Replace waiting orders for these legs with fresh ones; sells go first so spot buys can use the cash."""
    syms = set(syms)
    keep = [o for o in st["pending"] if o["sym"] not in syms]
    new = [{**o, "why": why, "created": now.isoformat(timespec="seconds")} for o in _orders(st, q, syms, band)]
    st["pending"] = sorted(keep + new, key=lambda o: o["side"] != "SELL")


def _fill(st: dict, s: str, signed: float, px: float, fee: float):
    if s.endswith("_PERP"):
        p = st["perp"].setdefault(s, {"qty": 0.0, "avg": 0.0})
        q0, a0 = p["qty"], p["avg"]
        q1 = q0 + signed
        if q0 == 0 or (q0 > 0) == (signed > 0):
            p["avg"] = (abs(q0) * a0 + abs(signed) * px) / abs(q1)
        else:
            pnl = min(abs(signed), abs(q0)) * (px - a0) * (1 if q0 > 0 else -1)
            st["cash"] += pnl
            st["realized"] += pnl
            p["avg"] = px if abs(signed) > abs(q0) else a0
        p["qty"] = q1
        if abs(q1) * px < 1e-6:
            st["perp"].pop(s)
    else:
        p = st["spot"].setdefault(s, {"qty": 0.0, "avg": 0.0})
        if signed > 0:
            p["avg"] = (p["qty"] * p["avg"] + signed * px) / (p["qty"] + signed)
        else:
            st["realized"] += -signed * (px - p["avg"])
        p["qty"] += signed
        st["cash"] -= signed * px
        if p["qty"] * px < 1e-6:
            st["spot"].pop(s)
    st["cash"] -= fee
    st["fees"] += fee


def _execute(st: dict, q: dict, now: datetime):
    dec, left = decimals(), []
    now_ms = int(now.timestamp() * 1000)
    for o in st["pending"]:
        s = o["sym"]
        step = 10 ** -dec.get(s, 4)
        if o["qty"] < step:
            continue
        if s not in q or q[s]["spread"] > P.BAND:
            left.append({**o, "wait": "價差過大，等造市商回來報價"})
            continue
        bids, asks = P.depth(s)
        if not (bids and asks):
            left.append({**o, "wait": "盤口是空的，等待流動性"})
            continue
        qty = o["qty"] if s.endswith("_PERP") or o["side"] == "BUY" else min(o["qty"], st["spot"].get(s, {}).get("qty", 0.0))
        lv = [x for x in asks if x[0] <= asks[0][0] * (1 + P.BAND)] if o["side"] == "BUY" else [x for x in bids if x[0] >= bids[0][0] * (1 - P.BAND)]
        got, px = E.walk_book(lv, qty)
        got = P._floor(got, dec.get(s, 4))
        if got * px < MIN_USD:
            left.append({**o, "wait": "盤口深度不足，等待流動性"})
            continue
        if s.endswith("_PERP") and s not in st["perp"]:
            st["fund_t"][s] = now_ms  # only funding prints after we open the leg apply
        fee = got * px * FEE
        _fill(st, s, got if o["side"] == "BUY" else -got, px, fee)
        dm = (bids[0][0] + asks[0][0]) / 2  # slippage against the book we filled on, not a quote taken seconds earlier
        st["fills"].append({"t": now.isoformat(timespec="seconds"), "sym": s, "side": o["side"], "qty": got, "px": px, "mid": dm,
                            "fee": fee, "why": o["why"], "slip_bp": (px / dm - 1) * 1e4 * (1 if o["side"] == "BUY" else -1)})
        rest = o["qty"] - got
        if rest >= step and rest * px >= MIN_USD:
            left.append({**o, "qty": rest, "wait": "部分成交，剩餘等待流動性"})
    st["pending"] = left
    st["fills"] = st["fills"][-2000:]


def _funding(st: dict, q: dict, nxt: dict, now_ms: int):
    """Settle every funding print that passed while a perp leg was open (longs pay a positive rate, shorts receive it)."""
    for s, p in list(st["perp"].items()):
        if st["fund_next"].get(s, 0) and now_ms >= st["fund_next"][s]:
            for r in sorted(P._get(f"/market/fundingRates?symbol={s}&limit=30")["rates"], key=lambda r: r["fundingTime"]):
                if st["fund_t"].get(s, 0) < r["fundingTime"] <= now_ms:
                    pay = p["qty"] * _mid(q, s, p) * float(r["fundingRate"])  # ponytail: settled at the current mid, not the mark at print time
                    st["cash"] -= pay
                    st["funding"] += pay
                    st["fund_t"][s] = r["fundingTime"]
        if s in nxt:
            st["fund_next"][s] = nxt[s]


def _interest(st: dict, now: datetime):
    last = datetime.fromisoformat(st["int_t"])
    yrs = max((now - last).total_seconds(), 0) / (365 * 86400)
    if st["cash"] < 0:
        c = -st["cash"] * E.FUND["fin"] * yrs
        st["cash"] -= c
        st["interest"] += c
    st["int_t"] = now.isoformat(timespec="seconds")


def _mark(st: dict, q: dict, now: datetime, force=False):
    last = st["marks"][-1]["t"] if st["marks"] else None
    if force or not last or (now - datetime.fromisoformat(last)).total_seconds() >= P.MARK_EVERY:
        st["marks"].append({"t": now.isoformat(timespec="seconds"), "eq": round(equity(st, q), 2),
                            "spy": q.get(SPOT["SPY"], {}).get("mid"), "btc": q.get(PERP["BTC"], {}).get("mid")})
        st["marks"] = st["marks"][-20000:]


def _complete_us(C) -> bool:
    return C is not None and set(SPOT) <= set(C.columns) and len(C) > max(E.MOM_LB)


def _complete_cr(K) -> bool:
    return K is not None and set(YF.values()) <= set(K.columns) and len(K) > 220


def _crypto_frame(K: pd.DataFrame) -> pd.DataFrame:
    return K[[YF[c] for c in E.CRYPTO]].rename(columns={v: k for k, v in YF.items()})


def start(capital: float, us_fn, cr_fn, now=None) -> dict:
    now = now or datetime.now(P.ET)
    U, K = us_fn(), cr_fn()
    if not (_complete_us(U) and _complete_cr(K)):
        raise RuntimeError("Yahoo 行情不完整，暫時無法計算訊號，請稍後再試")
    U = U[U.index < pd.Timestamp(now.date())]
    K = K[K.index < pd.Timestamp(now.astimezone(UTC).date())]
    q = quotes()
    if SPOT["SPY"] not in q or PERP["BTC"] not in q:
        raise RuntimeError("取不到 Pionex 報價，請稍後再試")
    st = {"v": 1, "inception": now.isoformat(timespec="seconds"), "capital": capital, "cash": capital, "spot": {}, "perp": {},
          "fees": 0.0, "funding": 0.0, "interest": 0.0, "realized": 0.0, "pending": [], "fills": [], "marks": [], "history": [],
          "targets": {}, "fund_t": {}, "fund_next": {}, "int_t": now.isoformat(timespec="seconds"),
          "us_sig": U.index[-1].strftime("%Y-%m-%d"), "cr_bar": K.index[-1].strftime("%Y-%m-%d"),
          "spy0": q[SPOT["SPY"]]["mid"], "btc0": q[PERP["BTC"]]["mid"]}
    with LOCK:
        st["targets"] = us_targets(U) | crypto_targets(_crypto_frame(K))
        _plan(st, q, set(st["targets"]), 0.0, "開始模擬：用最新收盤訊號建倉", now)
        st["history"].append({"t": st["inception"], "us": st["us_sig"], "crypto": st["cr_bar"], "targets": st["targets"]})
        _execute(st, q, now)
        st["fund_next"] = {s: t for s, t in next_funding().items() if s in st["perp"]}
        _mark(st, q, now, force=True)
        save(st)
    return st


def tick(us_fn, cr_fn, now=None):
    """One pass: settle funding and interest, refresh signals when a new bar closes, work orders, mark equity."""
    with LOCK:
        st = load()
        if not st:
            return
        now = now or datetime.now(P.ET)
        now_ms = int(now.timestamp() * 1000)
        q = quotes()
        _funding(st, q, next_funding(), now_ms)
        _interest(st, now)
        try:
            U = us_fn()
        except Exception:
            U = None  # a Yahoo hiccup must not stop order working, funding or marks
        if _complete_us(U):
            done = U[U.index < pd.Timestamp(now.year, now.month, 1)]
            if len(done) > max(E.MOM_LB) and done.index[-1].strftime("%Y-%m-%d") > st["us_sig"]:
                st["us_sig"] = done.index[-1].strftime("%Y-%m-%d")
                st["targets"] = {k: v for k, v in st["targets"].items() if k.endswith("_PERP")} | us_targets(done)
                _plan(st, q, set(SPOT.values()), 0.02, f"{st['us_sig'][:7]} 月底：美股動能換股", now)
                st["history"].append({"t": now.isoformat(timespec="seconds"), "us": st["us_sig"], "targets": st["targets"]})
        try:
            K = cr_fn()
        except Exception:
            K = None
        if _complete_cr(K):
            done = K[K.index < pd.Timestamp(now.astimezone(UTC).date())]
            if done.index[-1].strftime("%Y-%m-%d") > st["cr_bar"]:
                st["cr_bar"] = done.index[-1].strftime("%Y-%m-%d")
                st["targets"] = {k: v for k, v in st["targets"].items() if not k.endswith("_PERP")} | crypto_targets(_crypto_frame(done))
                _plan(st, q, set(PERP.values()), BAND, f"{st['cr_bar']} 收盤：加密貨幣趨勢", now)
                st["history"].append({"t": now.isoformat(timespec="seconds"), "crypto": st["cr_bar"]})
                st["history"] = st["history"][-1000:]
        if st["pending"]:
            _execute(st, q, now)
        for s in st["perp"]:
            st["fund_next"].setdefault(s, 0)
        _mark(st, q, now)
        save(st)


# ---------------------------------------------------------------- live validation
def tracking(st: dict, U: pd.DataFrame, K: pd.DataFrame) -> dict:
    """Paper account vs the backtest model over the same US sessions: paper equity at each 16:00 New York close (nearest
    30-minute mark) against the model's day return. The gap is implementation: fills, slippage, funding, timing."""
    D = E.fund_backtest(U, _crypto_frame(K))
    m = pd.Series([x["eq"] for x in st["marks"]], pd.to_datetime([x["t"] for x in st["marks"]], utc=True))
    rows = []
    for d in D.index[D.index > pd.Timestamp(st["inception"][:10])]:
        close = pd.Timestamp(d.year, d.month, d.day, 16, tz=P.ET).tz_convert("UTC")
        i = m.index.get_indexer([close], method="nearest")[0] if len(m) else -1
        if i >= 0 and abs(m.index[i] - close) <= pd.Timedelta(minutes=45):
            rows.append((d, float(m.iloc[i]), float(D.fund[d])))
    pairs = [(rows[k][1] / rows[k - 1][1] - 1, rows[k][2]) for k in range(1, len(rows))]  # needs two consecutive closes
    fills = st["fills"]
    notional = sum(f["qty"] * f["px"] for f in fills)
    cost = sum(f["fee"] + f["qty"] * f["px"] * max(f["slip_bp"], 0) / 1e4 for f in fills)
    out = {"sessions": len(pairs), "cost_bp": cost / notional * 1e4 if notional else None, "model_cost_bp": E.FUND["cost"] * 1e4}
    if pairs:
        p, mo = np.array(pairs).T
        out |= {"paper": float(np.prod(1 + p) - 1), "model": float(np.prod(1 + mo) - 1),
                "te": float(np.std(p - mo) * np.sqrt(252)) if len(pairs) > 1 else None}
    return out


# ---------------------------------------------------------------- read model
def view(us_fn, cr_fn) -> dict:
    now = datetime.now(P.ET)
    q = quotes()
    st = load()
    K = cr_fn()
    cr_rows = []
    if _complete_cr(K):
        C = _crypto_frame(K[K.index < pd.Timestamp(now.astimezone(UTC).date())])
        W = E.crypto_weights(C).iloc[-1]
        vote = E.crypto_vote(C).iloc[-1]
        vol = C.pct_change().rolling(30).std().iloc[-1] * (365 ** 0.5)
        cr_rows = [{"c": c, "sym": PERP[c], "vote": num(float(vote[c]), 2), "vol": num(float(vol[c]), 3), "w": num(float(W[c]), 4),
                    "target": num(E.FUND["lev"] * E.FUND["w_crypto"] * float(W[c]), 4)} for c in E.CRYPTO]
    U = us_fn()
    us = P.signal(U[U.index < pd.Timestamp(now.date())]) if _complete_us(U) else None
    out = {"started": bool(st), "now": now.isoformat(timespec="seconds"), "crypto": cr_rows, "us": us, "config": E.FUND,
           "next_us": P.next_rebalance(now).isoformat()}
    if not st:
        return out
    eq = equity(st, q)
    gross, net = exposure(st, q)
    legs = []
    for s, p in list(st["spot"].items()) + list(st["perp"].items()):
        m = _mid(q, s, p)
        perp = s.endswith("_PERP")
        legs.append({"sym": s, "name": s.replace("_USDT_PERP", "").replace("_USDT", ""), "sleeve": "加密趨勢" if perp else "美股動能",
                     "kind": "合約" if perp else "現貨", "qty": p["qty"], "avg": p["avg"], "mid": m, "value": p["qty"] * m,
                     "w": p["qty"] * m / eq if eq else 0.0, "pnl": p["qty"] * (m - p["avg"]), "target": st["targets"].get(s, 0.0)})
    legs.sort(key=lambda r: (r["sleeve"], -abs(r["value"])))
    eqs = pd.Series([st["capital"]] + [m["eq"] for m in st["marks"]] + [eq])
    curve = st["marks"] + [{"t": now.isoformat(timespec="seconds"), "eq": round(eq, 2), "spy": q.get(SPOT["SPY"], {}).get("mid"),
                            "btc": q.get(PERP["BTC"], {}).get("mid")}]
    spy, btc = q.get(SPOT["SPY"], {}).get("mid"), q.get(PERP["BTC"], {}).get("mid")
    track = tracking(st, U, K) if _complete_us(U) and _complete_cr(K) else None
    return {**out, "inception": st["inception"], "capital": st["capital"], "equity": eq, "total": eq / st["capital"] - 1, "track": track,
            "spy": spy / st["spy0"] - 1 if spy else None, "btc": btc / st["btc0"] - 1 if btc else None,
            "mdd": float((eqs / eqs.cummax() - 1).min()), "gross": gross / eq if eq else 0.0, "net": net / eq if eq else 0.0,
            "cash": st["cash"], "fees": st["fees"], "funding": st["funding"], "interest": st["interest"], "realized": st["realized"],
            "legs": legs, "pending": st["pending"], "fills": st["fills"][::-1][:150], "us_sig": st["us_sig"], "cr_bar": st["cr_bar"],
            "curve": {"t": [x["t"] for x in curve], "eq": [x["eq"] / st["capital"] for x in curve],
                      "spy": [x["spy"] / st["spy0"] if x.get("spy") else None for x in curve],
                      "btc": [x["btc"] / st["btc0"] if x.get("btc") else None for x in curve]}}
