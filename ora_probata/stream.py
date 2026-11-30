"""即時行情: one Pionex public WebSocket streaming the top of the book (DEPTH, 5 levels, ~2 pushes a second) for the main
universe: mainstream crypto perps, US stock perps (24/7 quotes), and the spot tokens the paper accounts hold.
Keeps the latest quote and a STEP-second mid history per symbol in memory and reconnects by itself.
Best-effort by design: radar.py's REST scan stays the fallback when the stream is down."""
import asyncio
import json
import logging
import threading
import time
from collections import deque

import websockets

from . import engine as E

log = logging.getLogger("quantdesk.stream")
URL = "wss://ws.pionex.com/wsPub"
CRYPTO = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK", "AVAX", "DOT", "LTC", "BCH", "TRX", "SUI", "HYPE", "UNI",
          "XMR", "ZEC", "NEAR", "ICP"]  # mainstream + every coin the fund trades
STOCKS = ["SPY", "QQQ", "AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "TSM", "NFLX", "PLTR", "COIN",
          "MSTR", "MU", "LITE", "CRCL", "SLV", "USO"]  # quoted through their perps: the most liquid 24/7 market per stock
PERP = {**{c: f"{c}_USDT_PERP" for c in CRYPTO}, **{s: f"{s}X_USDT_PERP" for s in STOCKS}}
SPOT = sorted({f"{x}_USDT" for x in E.TOKENS.values()})  # the spot tokens the momentum sleeve holds
SYMBOLS = list(PERP.values()) + SPOT
NAME = {**{PERP[c]: (c, "c") for c in CRYPTO}, **{PERP[t]: (t, "s") for t in STOCKS}, **{f"{x}_USDT": (x, "t") for x in E.TOKENS.values()}}
STEP, KEEP = 5, 7200  # seconds between stored mids / seconds of history kept
SUB_GAP = 0.3  # Pionex closes the socket ("rate limit") when subscriptions arrive faster than a few per second

SUBSCRIBED: set = set()  # acknowledged on the current connection
BOOK: dict = {}  # symbol -> {"bid", "ask", "mid", "bq", "aq", "ts" (exchange ms), "rx" (local s)}
HIST: dict = {}  # symbol -> deque[(local s, mid)]
STAT = {"connected": False, "since": None, "subs": 0, "msgs": 0, "rate": 0.0, "reconnects": 0, "error": ""}
LAT: deque = deque(maxlen=400)  # exchange timestamp -> received, ms, for books that just changed


def on_depth(d: dict, now: float):
    """Apply one DEPTH push: best bid/ask, 5-level sizes, and a mid sample every STEP seconds."""
    b, a = d.get("data", {}).get("bids") or [], d.get("data", {}).get("asks") or []
    if not b or not a:
        return
    bid, ask = float(b[0][0]), float(a[0][0])
    if bid <= 0 or ask <= 0:
        return
    s = d["symbol"]
    ts = d.get("timestamp", 0)
    if ts and 0 <= now * 1000 - ts < 5000:  # a quiet book repeats an old timestamp: that is not latency
        LAT.append(now * 1000 - ts)
    BOOK[s] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": (ask - bid) / ((ask + bid) / 2),
               "bq": sum(float(x[1]) for x in b), "aq": sum(float(x[1]) for x in a), "ts": d.get("timestamp", 0), "rx": now}
    h = HIST.setdefault(s, deque(maxlen=KEEP // STEP + 1))
    if not h or now - h[-1][0] >= STEP:
        h.append((now, BOOK[s]["mid"]))


def quote(s: str, max_age: float = 10.0) -> dict | None:
    """Latest streamed quote if it is fresh."""
    b = BOOK.get(s)
    return b if b and time.time() - b["rx"] <= max_age else None


def change(s: str, seconds: float, now: float | None = None) -> float | None:
    """Mid change over the last `seconds` from the stream history (None while the history is shorter)."""
    h, b = HIST.get(s), BOOK.get(s)
    if not h or not b:
        return None
    now = now or time.time()
    snap = list(h)  # copied in C under the GIL: iterating the live deque races the socket thread's appends
    old = next((m for t, m in reversed(snap) if now - t >= seconds - STEP), None)
    return b["mid"] / old - 1 if old else None


def spark(s: str, points: int = 48) -> list:
    """Evenly thinned mids of the kept history, for sparklines."""
    h = list(HIST.get(s, ()))
    k = max(1, len(h) // points)
    return [round(m, 8) for _, m in h[::k]][-points:]


def add(symbols: dict):
    """Stream extra markets too ({symbol: name}, e.g. watchlist stocks); the live connection picks them up within seconds."""
    for s, name in symbols.items():
        if s not in NAME:
            NAME[s] = (name, "w")  # "w": streamed for other pages, not shown on the radar board
            SYMBOLS.append(s)


async def _subscribe(ws):
    try:
        while True:  # the first pass subscribes everything; later passes catch symbols added since
            for s in [x for x in SYMBOLS if x not in SUBSCRIBED]:
                SUBSCRIBED.add(s)
                await ws.send(json.dumps({"op": "SUBSCRIBE", "topic": "DEPTH", "symbol": s, "limit": 5}))
                await asyncio.sleep(SUB_GAP)
            await asyncio.sleep(5)
    except websockets.ConnectionClosed:
        pass  # the reader loop sees the same close and reconnects


async def _run():
    wait, count, t0 = 1, 0, time.time()
    while True:
        try:
            async with websockets.connect(URL, max_size=2 ** 22, ping_interval=None, open_timeout=15) as ws:
                STAT.update(connected=True, since=time.time(), subs=0, error="")
                SUBSCRIBED.clear()
                wait = 1
                sub = asyncio.create_task(_subscribe(ws))
                async for raw in ws:
                    now = time.time()
                    d = json.loads(raw)
                    if d.get("op") == "PING":
                        await ws.send(json.dumps({"op": "PONG", "timestamp": int(now * 1000)}))
                    elif d.get("type") == "SUBSCRIBED":
                        STAT["subs"] += 1
                    elif d.get("topic") == "DEPTH":
                        on_depth(d, now)
                        count += 1
                    elif d.get("code"):
                        STAT["error"] = f"{d.get('code')}: {d.get('message', '')}"[:200]
                    if now - t0 >= 10:
                        STAT.update(rate=count / (now - t0), msgs=STAT["msgs"] + count)
                        count, t0 = 0, now
                sub.cancel()
        except Exception as e:  # dropped socket, DNS, rate limit close: back off and reconnect
            STAT["error"] = str(e)[:200]
            log.warning("stream disconnected: %s", e)
        STAT.update(connected=False, reconnects=STAT["reconnects"] + 1)
        await asyncio.sleep(wait)
        wait = min(wait * 2, 60)


def backfill(get, minutes: int = 120, pause: float = 0.2):
    """Seed each history with 1-minute kline closes so changes and sparklines work right after a restart."""
    for s in SYMBOLS:
        try:
            ks = get(f"/market/klines?symbol={s}&interval=1M&limit={minutes}")["klines"]
        except Exception as e:  # a missing history only means a slower warm-up
            log.warning("backfill %s failed: %s", s, e)
            continue
        h = HIST.setdefault(s, deque(maxlen=KEEP // STEP + 1))
        first = h[0][0] if h else float("inf")
        seed = sorted((k["time"] / 1000 + 60, float(k["close"])) for k in ks if float(k["close"]) > 0 and k["time"] / 1000 + 60 < first)
        h.extendleft(reversed(seed[-(h.maxlen - len(h)):] if h.maxlen > len(h) else []))
        time.sleep(pause)


def start(get=None):
    threading.Thread(target=lambda: asyncio.run(_run()), daemon=True, name="stream").start()
    if get:
        threading.Thread(target=backfill, args=(get,), daemon=True, name="stream-backfill").start()


def health() -> dict:
    ages = [time.time() - b["rx"] for b in BOOK.values()]
    lat = sorted(LAT)
    return {**STAT, "symbols": len(SYMBOLS), "live": sum(1 for a in ages if a <= 10), "lat_ms": lat[len(lat) // 2] if lat else None,
            "uptime": time.time() - STAT["since"] if STAT["connected"] and STAT["since"] else 0}
