"""Ora Probata API: market data (yfinance), caching, settings, the daily review and HTTP routes.
Analytics live in engine.py. Run: ./start.sh  ->  http://127.0.0.1:8811"""
import asyncio
import base64
import json
import logging
import os
import re
import secrets
import shutil
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
import yfinance as yf
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import bots
from . import chat
from . import engine as E
from . import fundamentals as FU
from . import fund
from . import learn
from . import news
from . import paper
from . import plans
from . import radar
from . import review
from . import stream
import gs_quant.timeseries as ts
from gs_quant.timeseries import Window

warnings.filterwarnings("ignore")
logging.getLogger("yfinance").setLevel(logging.CRITICAL)
log = logging.getLogger("quantdesk")
if not log.handlers:  # our modules' lines in data/server.log with the time (outages could not be dated without it)
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False
ROOT = Path(__file__).parent.parent
WEB, STATE = ROOT / "web", ROOT / "data" / "state.json"
num = E.num

# ---------------------------------------------------------------- input hygiene
TICKER_RE = re.compile(r"^[A-Z0-9^][A-Z0-9.\-=^]{0,15}$")


def norm(t: str) -> str:
    t = (t or "").strip().upper()
    if not TICKER_RE.match(t):
        raise HTTPException(400, f"代號格式不正確：{t or '空白'}")
    return t


def ccy(t: str) -> str:
    return "TWD" if t.endswith((".TW", ".TWO")) else "USD"


# ---------------------------------------------------------------- data layer
HIST_TTL, LIVE_TTL = 6 * 3600, 300  # long history refreshes every 6h, latest bars every 5 min


def stamp():
    now = time.time()
    return int(now // HIST_TTL), int(now // LIVE_TTL)


class _NoData(Exception):
    """Yahoo returned nothing: raised inside the cache so the failure is not kept for the whole bucket."""


@lru_cache(maxsize=48)
def _download_cached(tickers: tuple, period: str, bucket: int) -> pd.DataFrame:
    df = yf.download(list(tickers), period=period, auto_adjust=True, progress=False, threads=True, group_by="column")
    if df is None or df.empty:
        raise _NoData
    if not isinstance(df.columns, pd.MultiIndex):
        df.columns = pd.MultiIndex.from_product([df.columns, list(tickers)])
    return df


_DL_FAIL: dict = {}  # (tickers, period) -> time of the last failed download


def _download(tickers: tuple, period: str, bucket: int) -> pd.DataFrame:
    """Cached per time bucket, successes only: an empty answer (a Yahoo hiccup) used to be kept for the whole bucket
    (6 hours for history), blanking the bot research and the radar's US frames until it ended. Now it is tried again
    after two minutes."""
    if time.time() - _DL_FAIL.get((tickers, period), 0.0) < 120:
        return pd.DataFrame()
    try:
        return _download_cached(tickers, period, bucket)
    except _NoData:
        _DL_FAIL[(tickers, period)] = time.time()
        return pd.DataFrame()


def raw(tickers, period) -> pd.DataFrame:
    key, (bh, bl) = tuple(sorted(set(tickers))), stamp()
    hist, live = _download(key, period, bh), _download(key, "5d", bl)
    if hist.empty or live.empty:
        return live if hist.empty else hist
    return live.combine_first(hist)  # fresh bars win, a failed live fetch never blanks history


def ohlcv(df: pd.DataFrame, t: str):
    if df.empty or not isinstance(df.columns, pd.MultiIndex):
        return None  # Yahoo returned nothing (unknown ticker or outage)
    try:
        f = df.xs(t, axis=1, level=1)[["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
    except KeyError:
        return None
    if f.empty:
        return None
    if f["Volume"].fillna(0).median() > 0:
        f = f[f["Volume"] > 0]  # Yahoo pads market holidays with zero-volume copies of the prior bar
    return f


def closes(tickers, period="2y") -> pd.DataFrame:
    df = raw(tickers, period)
    cols = {t: f["Close"] for t in tickers if (f := ohlcv(df, t)) is not None}
    return pd.DataFrame(cols)


_FC, _FC_LOCK = {}, threading.Lock()


def frames(tickers) -> dict:
    """10-year indicator frames, recomputed only when new bars arrive."""
    st, out, need = stamp(), {}, []
    for t in dict.fromkeys(tickers):
        hit = _FC.get(t)
        if hit and hit[0] == st:
            out[t] = hit[1]
        else:
            need.append(t)
    if need:
        df = raw(need, "10y")
        src = {t: f for t in need if (f := ohlcv(df, t)) is not None and len(f) >= 60}
        def safe(df):
            try:
                return E.frame(df)
            except Exception:  # e.g. a listing too young for an indicator's window: skip that ticker, keep the rest
                return None
        with ThreadPoolExecutor(8) as ex:
            for t, F in zip(src, ex.map(safe, src.values())):
                if F is None:
                    continue
                with _FC_LOCK:
                    _FC[t] = (st, F)
                out[t] = F
    return out


def frame_or_404(t):
    F = frames([t]).get(t)
    if F is None:
        raise HTTPException(404, f"找不到 {t} 的行情。美股直接輸入代號（例如 NVDA），台股加 .TW")
    return F


@lru_cache(maxsize=1024)
def _calendar_cached(t: str, day: str) -> dict:
    cal = yf.Ticker(t).calendar or {}  # a failure raises, so the cache keeps successes only

    def first(v):
        v = v[0] if isinstance(v, (list, tuple)) and v else v
        return v.isoformat() if isinstance(v, date) else None

    return {"earnings": first(cal.get("Earnings Date")), "exdiv": first(cal.get("Ex-Dividend Date"))}


_CAL_FAIL: dict = {}  # ticker -> time of the last failed calendar fetch


def _calendar(t: str, day: str) -> dict:
    """Next earnings and ex-dividend dates. A failed fetch used to be cached for the whole day, hiding an upcoming
    report from the page and the story; now it is tried again after ten minutes."""
    if t.startswith("^") or "=" in t or t.endswith("-USD") or time.time() - _CAL_FAIL.get(t, 0.0) < 600:
        return {}
    try:
        return _calendar_cached(t, day)
    except Exception:
        _CAL_FAIL[t] = time.time()
        return {}


def calendars(tickers) -> dict:
    day = date.today().isoformat()
    with ThreadPoolExecutor(8) as ex:
        return dict(zip(tickers, ex.map(lambda t: _calendar(t, day), tickers)))


def events_for(cal: dict, today: date) -> dict:
    out = {}
    for k in ("earnings", "exdiv"):
        if cal.get(k):
            d = (date.fromisoformat(cal[k]) - today).days
            if d >= -1:
                out[k], out[f"{k}_days"] = cal[k], d
    return out


# ---------------------------------------------------------------- persistence (settings)
DEFAULTS = {"account": 100_000.0, "base": "USD", "risk_pct": 1.0, "max_pos_pct": 20.0, "heat_max": 6.0,
            "watchlist": E.DEFAULT_WATCH}
_STATE_LOCK = threading.RLock()


def read_state() -> dict:
    with _STATE_LOCK:
        try:
            st = json.loads(STATE.read_text(encoding="utf-8"))
        except FileNotFoundError:
            st = {}
        except json.JSONDecodeError:
            # never overwrite settings we cannot read; the user can restore state.json.bak
            raise HTTPException(500, f"{STATE.name} 無法解析，請檢查檔案或用 {STATE.name}.bak 還原")
        st["settings"] = {**DEFAULTS, **st.get("settings", {})}
        return st


def write_state(st: dict):
    with _STATE_LOCK:
        STATE.parent.mkdir(exist_ok=True)
        if STATE.exists():
            shutil.copy2(STATE, STATE.with_name(STATE.name + ".bak"))
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, STATE)  # atomic: a crash mid-write leaves the old file intact


# ---------------------------------------------------------------- market & scan (cached, computed in the background)
REQUIRED = ["SPY", "QQQ", "IWM", "^VIX", "^VIX3M", "^VIX9D", "HYG", "LQD", "HG=F", "GC=F", "^TNX", "^IRX",
            "DX-Y.NYB", "^SOX"] + [t for t, _ in E.SECTORS]
_MK_LOCK = threading.Lock()


@lru_cache(maxsize=2)
def _market(bucket: int) -> dict:
    C = closes(E.MARKET_TICKERS, "2y")
    missing = [t for t in REQUIRED if t not in C]
    if missing:
        raise HTTPException(503, f"行情來源暫時取不到：{', '.join(missing)}。請稍後按重新整理")
    reg = E.regime_us(C)
    board = [{"group": g, "items": [E.tile(C[t], t) for t in items if t in C]} for g, items in E.BOARD]
    sectors = E.perf_table(C, E.SECTORS)
    return {"regime": reg, "board": board, "sectors": sectors,
            "rrg": {"sectors": E.rrg(C, E.SECTORS, "SPY"), "mega": E.rrg(C, E.MEGA, "SPY")},
            "internals": E.internals(C), "brief": E.brief(reg, C, board, sectors),
            "asof": C["SPY"].dropna().index[-1].strftime("%Y-%m-%d"),
            "generated": datetime.now().isoformat(timespec="seconds")}


def market_data() -> dict:
    with _MK_LOCK:
        return _market(stamp()[1])


_ST_LOCK = threading.Lock()


@lru_cache(maxsize=2)
def _stocks(watch: tuple, bucket: int) -> dict:
    Fs = frames(list(watch))
    rs, cal, today = E.rs_ratings(Fs), calendars(list(Fs)), date.today()
    return {"rows": [{**E.watch_row(t, F, rs.get(t)), **events_for(cal.get(t, {}), today)} for t, F in Fs.items()],
            "missing": [t for t in watch if t not in Fs], "generated": datetime.now().isoformat(timespec="seconds")}


def stocks_data(watch) -> dict:
    with _ST_LOCK:
        return _stocks(tuple(watch), stamp()[1])


def edge_text(es: dict, side: str) -> str:
    if not es["n"]:
        return "歷史上沒有樣本"
    if side == "risk":
        return f"歷史 {es['n']} 次，{es['h']} 日後下跌機率 {1 - es['win']:.0%}（平常 {1 - es['base_win']:.0%}）"
    if side == "watch":
        return f"歷史 {es['n']} 次，{es['h']} 日平均波動 ±{es['avg']:.1%}（平常 ±{es['base_avg']:.1%}）"
    return f"歷史 {es['n']} 次，{es['h']} 日勝率 {es['win']:.0%}、平均 {es['avg']:+.1%}"


# ---------------------------------------------------------------- API models
class SettingsIn(BaseModel):
    account: float = Field(gt=0, le=1e12)
    base: Literal["USD", "TWD"] = "USD"
    risk_pct: float = Field(gt=0, le=10)
    max_pos_pct: float = Field(gt=0, le=100)
    heat_max: float = Field(gt=0, le=100)
    watchlist: list[str] = Field(min_length=1, max_length=80)

    @field_validator("watchlist")
    @classmethod
    def _wl(cls, v):
        out = list(dict.fromkeys(t.strip().upper() for t in v if t.strip()))
        bad = [t for t in out if not TICKER_RE.match(t)]
        if bad:
            raise ValueError(f"代號格式不正確：{', '.join(bad)}")
        return out


# ---------------------------------------------------------------- app
def tok_closes() -> pd.DataFrame:
    return closes(list(E.TOKENS), "2y")


def bot_closes(t: str):
    if t in fund.YF.values():  # crypto bots read the same exchange candles as the fund
        return cr_closes().get(t)
    return closes([t], "2y").get(t)


@lru_cache(maxsize=4)
def _pionex_daily(bucket: int) -> pd.DataFrame:
    cols = {}
    for c, yt in fund.YF.items():
        ks = paper._get(f"/market/klines?symbol={c}_USDT_PERP&interval=1D&limit=500")["klines"]
        cols[yt] = pd.Series({pd.Timestamp(k["time"], unit="ms"): float(k["close"]) for k in ks})
    return pd.DataFrame(cols).sort_index()


def cr_closes() -> pd.DataFrame:
    """Crypto signals come from the perps the fund trades: Pionex daily candles (UTC days, today's bar still forming),
    refreshed every LIVE_TTL. Yahoo is the fallback. Columns keep the Yahoo names the fund expects."""
    try:
        return _pionex_daily(stamp()[1])
    except (OSError, RuntimeError, KeyError, ValueError) as e:
        log.warning("Pionex daily candles unavailable, using Yahoo: %s", e)
        return closes(list(fund.YF.values()), "2y")


ETF_LIKE = {"SPY", "QQQ", "SLV", "USO", "SMH", "SOXX", "EWJ", "EWY", "EWZ", "VGK", "XLP", "XLV", "URA", "URNM", "UNG", "BNO", "CPER", "GSG", "IWM", "DIA",
            "GLD", "TLT", "KORU"}  # no earnings reports


@lru_cache(maxsize=512)
def _earnings(t: str, day: str) -> tuple:
    """Recent and upcoming earnings report times (UTC) for one ticker, refreshed once a day. A failure raises, so the
    cache keeps successes only."""
    e = yf.Ticker(t).get_earnings_dates(limit=6)
    return tuple(sorted(ts.tz_convert("UTC").to_pydatetime() for ts in e.index)) if e is not None and not e.empty else ()


_EARN_FAIL: dict = {}  # ticker -> time of its last failed fetch: retried after half an hour, not the next day


def _earnings_safe(t: str, day: str) -> tuple:
    if time.time() - _EARN_FAIL.get(t, 0.0) < 1800:
        return ()
    try:
        return _earnings(t, day)
    except Exception:
        _EARN_FAIL[t] = time.time()
        return ()


def earnings_times(tickers) -> dict:
    """{ticker: (report times...)} for the stocks whose perps are streamed; used by the radar's earnings-gap plans."""
    day = date.today().isoformat()
    with ThreadPoolExecutor(6) as ex:
        return dict(zip(tickers, ex.map(lambda t: _earnings_safe(t, day), tickers)))


def stock_closes() -> pd.DataFrame:
    return closes(stream.STOCKS, "1mo")


def _warm():
    """Keep the market page and the stock list hot so they open instantly, and run the paper-trading loop."""
    while True:
        try:
            market_data()
            stocks_data(read_state()["settings"]["watchlist"])
        except Exception as e:  # network hiccups must not kill the loop
            log.warning("background refresh failed: %s", e)
        try:
            paper.tick(tok_closes)
        except Exception as e:
            log.warning("paper trading pass failed: %s", e)
        try:
            fund.tick(tok_closes, cr_closes)
        except Exception as e:
            log.warning("fund pass failed: %s", e)
        try:
            bots.tick(bot_closes)
            _mom_research(stamp()[0])  # warm the slow research pages too
            _bot_research(stamp()[0])
            _fund_research(stamp()[0])
        except Exception as e:
            log.warning("bot pass failed: %s", e, exc_info=not isinstance(e, (OSError, RuntimeError, HTTPException)))  # traceback for bugs, not outages
        time.sleep(60)


_LOCK: list = []


def single_instance(wait: float = 20.0):
    """Only one Ora Probata may run the background work (paper trading, alerts) on this data folder. A restart waits for
    the old process to let go; a second copy started by mistake gives up instead of trading twice."""
    import fcntl
    STATE.parent.mkdir(exist_ok=True)
    f = open(STATE.parent / "server.lock", "w")
    t0 = time.time()
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            _LOCK.append(f)  # held for the life of the process
            return
        except BlockingIOError:
            if time.time() - t0 > wait:
                raise RuntimeError("另一個 Ora Probata 已經在執行（data/server.lock 被占用），這個不啟動")
            time.sleep(0.5)


def _review_history(sym: str) -> list | None:
    """The rules replayed on one market's daily bars, for the daily review's check of each closed plan."""
    try:
        return _signal_history(sym, int(time.time() // 3600)).get("trades") or None
    except Exception:  # no bars this time: the review marks the plan as not checked
        return None


def _review_closes(t: str):
    """Daily closes of one ticker, for the growth reports' 1/3/6/12-month outcomes in the daily review."""
    F = frames([t])
    return F[t].c if t in F else None


@asynccontextmanager
async def lifespan(_app):
    single_instance()
    threading.Thread(target=_warm, daemon=True).start()
    stream.start(paper._get)
    threading.Thread(target=stream_watchlist, daemon=True).start()
    radar.REVIEW.update(history=_review_history, closes=_review_closes)
    threading.Thread(target=radar.run, args=(tok_closes, cr_closes, bot_closes, stock_closes, lambda: frames(us_universe()),
                                             lambda: earnings_times([t for t in us_universe() if t not in ETF_LIKE])), daemon=True).start()
    threading.Thread(target=news.run, args=(event_watch, radar.alert), daemon=True).start()
    yield


app = FastAPI(title="Ora Probata", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=WEB), name="static")


PASSWORD = os.environ.get("QD_PASSWORD", "")  # set when start.sh opens the server to the home network


@app.middleware("http")
async def lan_password(request, call_next):
    """In LAN mode every request needs the password (HTTP Basic, any user name); the browser asks once and remembers."""
    if PASSWORD:
        h = request.headers.get("authorization", "")
        try:
            given = base64.b64decode(h[6:]).decode().partition(":")[2] if h.startswith("Basic ") else ""
        except ValueError:
            given = ""
        if not secrets.compare_digest(given.encode(), PASSWORD.encode()):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Ora Probata"'})
    return await call_next(request)


@app.middleware("http")
async def fresh_assets(request, call_next):
    r = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        r.headers["Cache-Control"] = "no-cache"  # browsers revalidate (a cheap 304), so updates show without a hard refresh
    return r


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/api/settings")
def get_settings():
    s = read_state()["settings"]
    return {**s, "names": {t: E.NAMES[t] for t in s["watchlist"] if t in E.NAMES}}  # extra key is ignored on PUT


@app.put("/api/settings")
def put_settings(q: SettingsIn):
    with _STATE_LOCK:
        st = read_state()
        st["settings"] = {**st["settings"], **q.model_dump()}  # keys the dialog does not show (heat_us) are kept
        write_state(st)
    threading.Thread(target=stream_watchlist, daemon=True).start()
    return st["settings"]


@app.post("/api/refresh")
def refresh():
    for f in (_download, _market, _stocks, _mom_research, _bot_research, _fund_research):
        f.cache_clear()
    with _FC_LOCK:
        _FC.clear()
    return {"ok": True}


def event_watch() -> list:
    """The stocks whose 8-Ks and headlines are followed: the watchlist and every stock the radar can trade."""
    return list(dict.fromkeys([*read_state()["settings"]["watchlist"], *us_universe()]))


def event_move(t: str, at: str) -> float | None:
    """The stock's move on the first session that closed after the event: what the market made of it."""
    F = frames([t]).get(t)
    if F is None:
        return None
    when = pd.Timestamp(at).tz_convert("America/New_York")
    day = when.normalize().tz_localize(None) + pd.Timedelta(days=int(when.hour >= 16))
    i = int(F.index.searchsorted(day))
    return num(F.c.iloc[i] / F.c.iloc[i - 1] - 1) if 0 < i < len(F) else None


@app.get("/api/events")
def events_api(days: int = 30, t: str | None = None):
    """The 事件 page: 8-Ks and kept headlines of the followed stocks, newest first, each with the stock's move on the
    session that followed. A reading and risk aid, never a signal."""
    ev = news.recent(max(1, min(days, 90)), norm(t) if t else None)
    try:
        frames(list({e["t"] for e in ev}))  # one download for every stock on the page
    except HTTPException:
        pass
    out = []
    for e in ev:
        try:
            out.append({**e, "move": event_move(e["t"], e["at"]), "name": E.NAMES.get(e["t"], "")})
        except (HTTPException, KeyError, ValueError):
            out.append({**e, "move": None, "name": E.NAMES.get(e["t"], "")})
    return {"events": out, "followed": len(event_watch()), "scan": dict(news.SCAN), "generated": datetime.now().isoformat(timespec="seconds")}


@app.post("/api/events/test")
def events_test():
    """A push drill: one clearly marked test event recorded and pushed the way a real severe one is."""
    return news.drill(radar.alert)


class UsageIn(BaseModel):
    kind: str = Field(max_length=24)
    what: str = Field(max_length=48)


@app.post("/api/usage", status_code=204)
def usage(q: UsageIn):
    """One line per page opened or action taken, in data/usage.jsonl on this computer only: R44 could not tell which
    pages are used because nothing recorded it."""
    with _STATE_LOCK, (STATE.parent / "usage.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"t": datetime.now().isoformat(timespec="seconds"), "kind": q.kind, "what": q.what}, ensure_ascii=False) + "\n")


@app.get("/api/market")
def market():
    return {**market_data(), "events": [e for e in news.recent(7) if e["level"] == "critical"][:6]}


@app.get("/api/stocks")
def stocks():
    """The 股票清單 page: each watchlist stock's price, returns, relative strength, technical state and next earnings,
    plus its 24/7 Pionex price where it trades there."""
    d = stocks_data(read_state()["settings"]["watchlist"])
    return {**d, "pionex": pionex_map([r["t"] for r in d["rows"]]), "events": news.latest()}


def stream_watchlist():
    """Watchlist stocks that trade on Pionex join the live stream, so every page shows their 24/7 price."""
    try:
        m = pionex_map(read_state()["settings"]["watchlist"])
        stream.add({x["sym"]: t for t, x in m.items()})
    except Exception as e:  # the stream works without them
        log.warning("watchlist stream: %s", e)


def pionex_map(tickers) -> dict:
    """ticker -> its Pionex market (perp first, else spot token) and the latest exchange mid, for 24/7 prices."""
    try:
        syms = _pionex_symbols(int(time.time() // 86400))
    except (OSError, RuntimeError):
        return {}
    out = {}
    for t in tickers:
        sym = next((x for x in (f"{t.replace('-', '')}X_USDT_PERP", f"{t.replace('-', '')}X_USDT") if x in syms), None)
        if sym:
            q = stream.quote(sym) or radar.S["q"].get(sym)
            out[t] = {"sym": sym, "mid": q and q["mid"]}
    return out


PERIOD_DAYS = {"3mo": 63, "6mo": 126, "1y": 252, "2y": 504, "5y": 1260, "10y": 2520}


NOT_SIGNAL = {"NVDL", "SOXL", "SOXS", "TQQQ", "SQQQ", "TSLL", "MSTU", "CONL", "KORU"}  # leveraged / inverse ETFs: the research doesn't cover them


@lru_cache(maxsize=2)
def pionex_stocks(bucket: int) -> tuple:
    """Every US stock or ETF Pionex lists as a perp (base like AAPLX, 2-decimal size and price: crypto perps differ),
    minus leveraged and inverse ETFs. The universe of the radar's US signals."""
    out = []
    for x in paper._get("/common/symbols?type=PERP")["symbols"]:
        base = x.get("baseCurrency", "")
        if base.endswith("X") and len(base) > 1 and x.get("basePrecision") == 2 and x.get("quotePrecision") == 2 and x["symbol"] == f"{base}_USDT_PERP":
            if base[:-1] not in NOT_SIGNAL:
                out.append(base[:-1])
    return tuple(sorted(set(out)))


def us_universe() -> list:
    """The streamed stocks first, then every other Pionex stock perp (falls back to the streamed list offline)."""
    try:
        more = pionex_stocks(int(time.time() // 86400))
    except (OSError, RuntimeError, KeyError):
        more = ()
    return list(dict.fromkeys([*stream.STOCKS, *more]))


@lru_cache(maxsize=4)
def _pionex_symbols(bucket: int) -> set:
    return {x["symbol"] for typ in ("", "?type=PERP") for x in paper._get(f"/common/symbols{typ}")["symbols"]}


def pionex_quote(t: str, F: pd.DataFrame) -> dict | None:
    """The exchange's 24/7 price for a US ticker (its Pionex perp, else its spot token) against the last official close."""
    try:
        syms = _pionex_symbols(int(time.time() // 86400))
    except (OSError, RuntimeError):
        return None
    sym = next((s for s in (f"{t.replace('-', '')}X_USDT_PERP", f"{t.replace('-', '')}X_USDT") if s in syms), None)
    if not sym:
        return None
    q = stream.quote(sym) or radar.S["q"].get(sym)
    done = bots.completed(F.c.dropna(), "us", datetime.now(paper.ET))
    base = float(done.iloc[-1]) if len(done) else None
    return {"sym": sym, "mid": q and q["mid"], "base": base, "base_day": done.index[-1].strftime("%Y-%m-%d") if len(done) else None,
            "chg": q["mid"] / base - 1 if q and base else None, "live": sym in stream.SYMBOLS}


@app.get("/api/ticker")
def ticker(t: str, period: str = "1y"):
    t = norm(t)
    F = frame_or_404(t)
    B = frames(["SPY"]).get("SPY")
    try:
        reg = market_data()["regime"]
    except HTTPException:
        reg = None
    V = F.iloc[-PERIOD_DAYS.get(period, 252):]
    start, x = len(F) - len(V), F.iloc[-1]
    setups, active, markers = [], [], []
    for k, cfg in E.SETUPS.items():
        a, days, cond = E.setup_status(F, cfg)
        es = E.event_study(F, cond, cfg["h"], cfg["side"])
        idx = es.pop("idx")
        markers += [{"k": k, "name": cfg["name"], "side": cfg["side"], "date": F.index[i].strftime("%Y-%m-%d"),
                     "price": num(F.c.iloc[i], 2)} for i in idx if i >= start]
        item = {"key": k, "name": cfg["name"], "side": cfg["side"], "why": cfg["why"], "exit": cfg["exit"],
                "active": a, "days": days, "edge": es, "edge_text": edge_text(es, cfg["side"])}
        setups.append(item)
        if a:
            active.append(item)
    levels, ex, tq = E.key_levels(F), E.expected_move(F), E.trend_quality(F.c)
    rel3m = float(x.r63 - B.r63.iloc[-1]) if B is not None and t != "SPY" else None
    ev = events_for(calendars([t]).get(t, {}), date.today())
    stats = E.metrics(V.c)
    if B is not None and t != "SPY":
        common = V.index.intersection(B.index)
        if len(common) > 30:
            a_, b_ = F.c.reindex(common), B.c.reindex(common)
            stats["beta"] = num(ts.beta(a_, b_, Window(len(common) - 1, 0)).iloc[-1])
            stats["corr"] = num(ts.correlation(a_, b_, Window(len(common) - 1, 0)).iloc[-1])
    rl = E.rl
    return {
        "t": t, "name": E.NAMES.get(t, ""), "ccy": ccy(t), "asof": F.index[-1].strftime("%Y-%m-%d"),
        "last": num(x.c, 2), "chg": num(F.c.iloc[-1] / F.c.iloc[-2] - 1), "chg_abs": num(F.c.iloc[-1] - F.c.iloc[-2], 2),
        "chart": {"dates": E.dl(V.index), "o": rl(V.o, 2), "h": rl(V.h, 2), "l": rl(V.l, 2), "c": rl(V.c, 2),
                  "v": rl(V.v, 0), "sma20": rl(V.sma20, 2), "sma50": rl(V.sma50, 2), "sma200": rl(V.sma200, 2),
                  "bb_lo": rl(V.bb_lo, 2), "bb_hi": rl(V.bb_hi, 2), "rsi": rl(V.rsi14, 1), "macd": rl(V.macd, 3),
                  "macd_sig": rl(V.macd_sig, 3)},
        "markers": markers, "levels": levels, "expected": ex, "trend_q": tq, "setups": setups,
        "story": E.story(F, levels, active, reg, rel3m, "S&P 500", ev, ex, tq),
        "tech": E.tech_score(F), "season": E.seasonality(F.c), "stats": stats, "events": ev,
        "atr": num(x.atr, 2), "regime": reg and {k: reg[k] for k in ("score", "label")},
        "pionex": pionex_quote(t, F) if ccy(t) == "USD" else None,
        "news": news.recent(30, t)[:12],
    }


@app.get("/api/fundamentals")
def fundamentals_api(t: str):
    """The stock's last quarters, margins, cash flow, earnings surprises with the stock's reaction, estimates and their
    revisions, rating changes and valuation, with flags where reported numbers differ from the operating business."""
    t = norm(t)
    try:
        return FU.get(t, lambda: frames([t]).get(t))
    except LookupError as e:
        raise HTTPException(404, str(e))


US_RULES = ("Ora Probata 的美股規則（只有這些經過回測驗證）：(1) 短線超賣反彈：股價與 SPY 都在 200 日線上，RSI(2) 收盤跌破 5，且「大盤也超賣、"
            "比 200 日線高 6% 以上、5 日跌幅達 2.5 倍 ATR」至少符合兩項；收盤後在 Pionex 合約買進，第一個收盤高於前一天最高價出場。"
            "(2) 財報跳空延續：財報後開盤跳空 10% 以上（股價在 60 日線上時 7% 以上），開盤買進、2.5 倍 ATR 停損、持有 15 個交易日。"
            "(3) 週末回歸：Pionex 合約在週末偏離週五收盤 2.5% 以上並維持 5 分鐘時反向進場，回到偏離一半停利、偏離擴大到三倍停損，週一開盤前平倉。"
            "研究上做空大型美股都不賺錢，系統不發做空訊號。")


def chat_context(t: str) -> str:
    """What a chat session starts with: the stock's fundamentals, Ora Probata's technical read, and its signal rules."""
    parts = []
    try:
        parts.append(FU.brief(FU.get(t, lambda: frames([t]).get(t))))
    except LookupError as e:
        parts.append(f"（財報資料：{e}）")
    try:
        d = ticker(t, "1y")
        st, tech = d["story"], d["tech"]
        lv = "；".join(f"{x['label']} {x['price']}（{x['dist']:+.1%}）" for x in d["levels"][:8])
        parts.append(f"技術面（Ora Probata，{d['asof']}）：現價 {d['last']}，{st['headline']}；技術分 {tech['score']}（{tech['label']}）："
                     + "、".join(f"{c['name']} {c['reading']}" for c in tech["components"])
                     + f"\n關鍵價位：{lv}\n系統解讀：{st['plan']}" + (f"\n事件：{d['events']}" if d.get("events") else "")
                     + (f"\nPionex 合約 {d['pionex']['sym']} 現價 {d['pionex']['mid']}" if d.get("pionex") else ""))
        if d.get("news"):  # leads with their links: an 8-K is the company's own filing, a headline must be read before it is cited
            parts.append("最近 30 天的公司事件（Ora Probata 事件檔；SEC 8-K 與點名這家公司的報導，嚴重的標「嚴重」）：\n" + "\n".join(
                f"- {e['at'][:10]} {'嚴重・' if e['level'] == 'critical' else ''}{e['type']}：{e['title']}（{e['source']}）{e.get('url') or ''}" for e in d["news"]))
    except HTTPException as e:
        parts.append(f"（技術面資料：{e.detail}）")
    rules = US_RULES
    sig = (((radar.S.get("snap") or {}).get("levels") or {}).get("us") or {}).get(f"{t.replace('-', '')}X_USDT_PERP")
    if sig:
        rules += (f"\n這檔目前的超賣規則狀態：下一個收盤的買點 {sig.get('buy')}、200 日線 {sig.get('floor')}，"
                  f"{'符合條件' if sig.get('ok') else '目前不會觸發'}（{sig.get('why') or ''}）")
    parts.append(rules)
    return "\n\n".join(parts)


CHAT_STOP = {"EPS", "AI", "CEO", "CFO", "CPI", "GDP", "FCF", "HBM", "DRAM", "NAND", "QOQ", "YOY", "ATR", "RSI", "ETF", "USD", "TWD", "IPO",
             "TTM", "GAAP", "FY", "OK", "PE", "PS", "EV", "ROE", "ROI", "SEC", "FED", "FOMC", "AND", "THE", "TPU", "GPU", "CPU", "ARC", "CPO"}


def chat_mentions(t: str, msg: str) -> list:
    """Other stocks the message names (up to two): their numbers ride along so the answer can compare like with like."""
    known = set(E.NAMES) | set(stream.STOCKS)
    try:
        known |= set(pionex_stocks(int(time.time() // 86400)))
    except (OSError, RuntimeError, KeyError):
        pass
    out = []
    # whole upper-case words only (also next to Chinese text): "NVIDIA" is not NVDI, and "on" or "it" are not ON or IT
    for x in re.findall(r"(?<![A-Za-z0-9.])(?:[A-Z]{2,5}|\d{4}\.TW)(?![A-Za-z0-9])", msg):
        if x != t and x not in CHAT_STOP and x in known and x not in out:
            out.append(x)
    return out[:2]


class ChatIn(BaseModel):
    t: str
    message: str = Field(min_length=1, max_length=chat.MAX_LEN)


class ChatT(BaseModel):
    t: str


@app.post("/api/chat")
def chat_api(q: ChatIn):
    """One chat turn, streamed as server-sent events; Claude Code does the thinking (see chat.py)."""
    t = norm(q.t)

    def gen():
        extra = []
        for o in chat_mentions(t, q.message):
            yield f"data: {json.dumps({'type': 'status', 'text': f'整理 {o} 的財報資料'}, ensure_ascii=False)}\n\n"
            try:
                extra.append(f"【另外提到的股票：{o}】\n" + FU.brief(FU.get(o, lambda: frames([o]).get(o))))
            except LookupError:
                pass
        tz = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z（UTC%z）")
        for ev in chat.stream(t, q.message, lambda: chat_context(t), tz, "\n\n".join(extra)):
            yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/chat/history")
def chat_history(t: str):
    t = norm(t)
    return {"t": t, **chat.view(t), "busy": chat.busy(t), "available": bool(chat.claude_bin())}


@app.get("/api/chat/file")
def chat_file(name: str):
    """One conversation file, read-only, by the name a research note cites (old/MU-20261106-142725.jsonl) or the list shows."""
    rows = chat.read(name)
    if rows is None:
        raise HTTPException(404, "找不到這段對話")
    return {"name": name, "messages": rows}


@app.post("/api/chat/reset")
def chat_reset(q: ChatT):
    t = norm(q.t)
    chat.stop(t)
    chat.reset(t)
    return {"ok": True}


@app.post("/api/chat/stop")
def chat_stop(q: ChatT):
    return {"stopped": chat.stop(norm(q.t))}


@app.post("/api/report")
def growth_report_start(q: ChatT):
    """成長股報告: one background Claude call with web tools (minutes, on the subscription). Returns the panel's view at
    once with the job running; the page polls GET. It sees the fundamentals only: no chat context, US_RULES or radar."""
    t = norm(q.t)
    try:
        return chat.report_start(t, lambda: FU.get(t, lambda: frames([t]).get(t)))
    except chat.Refused as e:
        raise HTTPException(409, str(e))


@app.get("/api/report")
def growth_report(t: str, v: str | None = None):
    """The report panel: the running job, the latest version, every version and the Claude usage; with v, that version
    in full (Markdown and 上一版→本次)."""
    r = chat.report_view(norm(t), v)
    if v and r["report"] is None:
        raise HTTPException(404, "找不到這一版報告")
    return r


@app.post("/api/report/stop")
def growth_report_stop(q: ChatT):
    return {"stopped": chat.report_stop(norm(q.t))}


# ---------------------------------------------------------------- paper trading on Pionex tokens
class PaperIn(BaseModel):
    capital: float = Field(ge=1000, le=1e9)


def _pionex(f, *a):
    try:
        return f(*a)
    except (OSError, RuntimeError) as e:  # urllib network errors are OSError
        raise HTTPException(503, f"Pionex 暫時連不上：{e}")


@app.get("/api/paper")
def paper_view():
    return _pionex(paper.view, tok_closes)


@app.post("/api/paper/start")
def paper_start(q: PaperIn):
    _pionex(paper.start, q.capital, tok_closes)
    return paper_view()


@lru_cache(maxsize=2)
def _mom_research(bucket: int) -> dict:
    C = closes(list(E.TOKENS), "max").loc["2006-01-01":]
    if not set(E.TOKENS) <= set(C.columns) or len(C) < 2500:  # a failed long download falls back to 5 days: never cache that
        raise HTTPException(503, "行情來源暫時取不到完整歷史，請稍後再試")
    eq, book, turn = E.mom_backtest(C)
    eq = eq.loc["2007-07-01":] / eq.loc["2007-07-01":].iloc[0]  # research window: every token but TSLA/META has a year of data
    bench = {t: (C[t].loc[eq.index] / C[t].loc[eq.index].iloc[0]) for t in ("SPY", "QQQ")}
    wk = eq.resample("W-FRI").last().dropna().index  # weekly points keep the payload small; stats use daily data
    yr = lambda s: (s.groupby(s.index.year).last() / s.groupby(s.index.year).last().shift(1).fillna(1) - 1)
    years = pd.DataFrame({"strat": yr(eq), "spy": yr(bench["SPY"]), "qqq": yr(bench["QQQ"])})
    return {"dates": E.dl(wk), "strat": E.rl(eq.reindex(wk, method="ffill"), 4),
            "spy": E.rl(bench["SPY"].reindex(wk, method="ffill"), 4), "qqq": E.rl(bench["QQQ"].reindex(wk, method="ffill"), 4),
            "dd": E.rl((eq / eq.cummax() - 1).reindex(wk, method="ffill"), 4),
            "stats": {"strat": E.metrics(eq), "spy": E.metrics(bench["SPY"]), "qqq": E.metrics(bench["QQQ"])},
            "years": [{"y": int(y), **{k: num(v) for k, v in r.items()}} for y, r in years.iterrows()],
            "turnover": num(turn, 2), "picks": [{"d": d.strftime("%Y-%m"), "t": list(tg)} for d, tg in book[-24:]],
            "research": E.MOM_RESEARCH, "start": eq.index[0].strftime("%Y-%m-%d"), "end": eq.index[-1].strftime("%Y-%m-%d")}


@app.get("/api/paper/research")
def paper_research():
    return _mom_research(stamp()[0])


# ---------------------------------------------------------------- strategy bots (BTC / LITE / MU on Pionex perps)
BOT_START = {"btc": "2014-09-17", "lite": "2015-07-23", "mu": "2003-01-01"}


@app.get("/api/bots")
def bots_view():
    return _pionex(bots.view)


@app.post("/api/bots/{b}/start")
def bot_start(b: str, q: PaperIn):
    if b not in E.BOTS:
        raise HTTPException(404, "沒有這個機器人")
    _pionex(bots.start, b, q.capital, bot_closes)
    return bots_view()


@lru_cache(maxsize=2)
def _bot_research(bucket: int) -> dict:
    out = {}
    day = date.today().isoformat()
    for b, cfg in E.BOTS.items():
        c = closes([cfg["data"]], "max").get(cfg["data"])
        if c is None:
            raise HTTPException(503, f"行情來源暫時取不到 {cfg['data']} 的歷史")
        c = bots.completed(c.loc[BOT_START[b]:].dropna(), cfg["session"], datetime.now(paper.ET))  # same bars the bot trades on
        if len(c) < 400 or c.index[0] > c.index[-1] - pd.Timedelta(days=400):
            raise HTTPException(503, f"行情來源暫時只給了 {cfg['data']} 的部分歷史，稍後再試")
        prints = _pionex(bots.funding_history, cfg["symbol"], day)
        yrs = max((prints.index[-1] - prints.index[0]).total_seconds() / (365.25 * 86400), 1e-9) if len(prints) else 1
        fund = E.funding_per_bar(prints, E.bar_ends(c.index, cfg["session"]), prints.sum() / yrs / cfg["ann"] if len(prints) else 0.0)
        expo = cfg["rule"](c)
        eq, held = E.bot_backtest(c, expo, cfg["cost"], fund)
        # buy & hold the way you could on Pionex: BTC on spot (no funding), stocks through the perp (funding included)
        bh, _ = E.bot_backtest(c, pd.Series(1.0, c.index), cfg["cost"], fund * (cfg["session"] != "utc"))
        base = c.index[c.index <= c.index[-1] - pd.Timedelta(days=365)][-1]  # the close one year ago is the starting point
        ly, lr = eq.index >= base, eq.index <= base
        lr_idx = eq.index[lr][260:]
        rel = lambda s, m: s[m] / s[m].iloc[0]
        trades = int((np.sign(held).diff().fillna(0) != 0)[ly].sum())  # entries, exits and flips; size tweaks don't count
        out[b] = {"dates": E.dl(eq.index[ly]), "strat": E.rl(rel(eq, ly), 4), "bh": E.rl(rel(bh, ly), 4), "expo": E.rl(held[ly], 2),
                  "ly": {"strat": E.ann_metrics(eq[ly], cfg["ann"]), "bh": E.ann_metrics(bh[ly], cfg["ann"])},
                  "lr": {"strat": E.ann_metrics(eq.loc[lr_idx], cfg["ann"]), "bh": E.ann_metrics(bh.loc[lr_idx], cfg["ann"]),
                         "since": lr_idx[0].strftime("%Y-%m-%d"), "until": lr_idx[-1].strftime("%Y-%m-%d")},
                  "trades": trades, "funding_yr": num(prints.sum() / yrs, 4) if len(prints) else None,
                  "now_expo": num(float(expo.iloc[-1]), 2), "asof": c.index[-1].strftime("%Y-%m-%d"), "reading": E.bot_reading(b, c)}
    return out


@app.get("/api/bots/research")
def bots_research():
    return _bot_research(stamp()[0])


# ---------------------------------------------------------------- 多策略組合 (US momentum spot + crypto trend perps, 1.5x)
@app.get("/api/fund")
def fund_view():
    return _pionex(fund.view, tok_closes, cr_closes)


@app.post("/api/fund/start")
def fund_start(q: PaperIn):
    _pionex(fund.start, q.capital, tok_closes, cr_closes)
    return fund_view()


@lru_cache(maxsize=2)
def _fund_research(bucket: int) -> dict:
    U = closes(list(E.TOKENS), "max").loc["2004-11-18":]
    K = closes(list(fund.YF.values()), "max")
    if not (set(E.TOKENS) <= set(U.columns) and set(fund.YF.values()) <= set(K.columns)) or len(U) < 2500 or len(K) < 1500:
        raise HTTPException(503, "行情來源暫時取不到完整歷史，請稍後再試")  # a failed long download falls back to 5 days: never cache that
    K = fund._crypto_frame(K).loc["2017-11-09":]
    D = E.fund_backtest(U, K).loc["2018-06-01":]
    eqs = {k: (1 + D[k]).cumprod() for k in ("fund", "us", "crypto")}
    eqs["spy"] = U["SPY"].reindex(D.index).ffill() / U["SPY"].reindex(D.index).ffill().iloc[0]
    btc = K["BTC"].reindex(D.index, method="ffill")
    eqs["btc"] = btc / btc.iloc[0]
    wk = D.resample("W-FRI").last().index
    pick = lambda s: E.rl(s.reindex(wk, method="ffill"), 4)
    years = {k: (1 + D[k]).groupby(D.index.year).prod() - 1 for k in ("fund", "us", "crypto")}
    years["spy"] = eqs["spy"].groupby(D.index.year).last() / eqs["spy"].groupby(D.index.year).last().shift(1).fillna(1) - 1
    years["btc"] = eqs["btc"].groupby(D.index.year).last() / eqs["btc"].groupby(D.index.year).last().shift(1).fillna(1) - 1
    return {"dates": E.dl(wk), **{k: pick(v) for k, v in eqs.items()},
            "stats": {k: E.ann_metrics(v, 252) for k, v in eqs.items()},
            "years": [{"y": int(y), **{k: num(float(years[k].get(y, np.nan))) for k in years}} for y in sorted(set(D.index.year))],
            "corr": num(float(D.us.corr(D.crypto)), 3), "start": D.index[0].strftime("%Y-%m-%d"), "end": D.index[-1].strftime("%Y-%m-%d"),
            "research": E.FUND_RESEARCH}


@app.get("/api/fund/research")
def fund_research():
    return _fund_research(stamp()[0])


# ---------------------------------------------------------------- 即時雷達 (live scanner + alerts)
class RadarCfg(BaseModel):
    mac: bool = True
    ntfy: str = Field("", max_length=64)
    push: list[Literal["critical", "action", "watch", "info"]] = ["critical", "action"]
    quiet: list[int] | None = None


@app.get("/api/radar")
def radar_view():
    return radar.view()


@app.get("/api/review")
def daily_review(d: str | None = None):
    """The 復盤 page: every review with something in it (newest first) and the latest in full; with d, that day's.
    Also each strategy's record as of now beside the research, and the learning rules with their versions."""
    if d:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) or not (r := review.load(d)) or r.get("empty"):
            raise HTTPException(404, "這一天沒有復盤")
        return {**r, "text": review.text(r)}
    days = review.index()
    latest = review.load(days[0]["date"]) if days else None
    ks, filt, ls = review.kinds(plans.load(), datetime.now().astimezone())
    return {"days": days, "latest": latest and {**latest, "text": review.text(latest)}, "label": review.LABEL, "kinds": ks, "filters": filt,
            "learn": {"version": ls["version"], "events": ls["events"][-30:][::-1], "versions": [{"v": v, "note": r.note} for v, r in learn.RULES.items()]},
            "cutoff": review.CUTOFF}


@app.get("/api/alerts")
def alerts(after: int = 0):
    return {"alerts": radar.recent(after)}


SYM_RE = re.compile(r"^[A-Z0-9]{1,24}_USDT(_PERP)?$")


@lru_cache(maxsize=256)
def _kline(sym: str, interval: str, bucket: int) -> list:
    ks = paper._get(f"/market/klines?symbol={sym}&interval={interval}&limit=500")["klines"]
    return [[k["time"], float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"]), float(k["volume"])] for k in reversed(ks)]


@app.get("/api/kline")
def kline(sym: str, interval: Literal["1M", "5M", "15M", "60M", "4H", "1D"] = "15M"):
    """Pionex candles for the chart drawer: the latest 500 bars (the page opens on the last ~120), cached 30 seconds."""
    if not SYM_RE.match(sym):
        raise HTTPException(422, "代號格式不正確")
    return {"sym": sym, "interval": interval, "bars": _pionex(_kline, sym, interval, int(time.time() // 30))}


@lru_cache(maxsize=96)
def _kline_long(sym: str, hour: int, pages: int = 3) -> list:
    """Up to pages x 500 daily candles, oldest first (the replay needs years, the chart shows 500)."""
    out, end = {}, None
    for _ in range(pages):
        ks = paper._get(f"/market/klines?symbol={sym}&interval=1D&limit=500" + (f"&endTime={end}" if end else ""))["klines"]
        for k in ks:
            out[k["time"]] = [k["time"], float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"]), float(k["volume"])]
        if len(ks) < 500:
            break
        end = min(k["time"] for k in ks) - 1
    return [out[t] for t in sorted(out)]


@lru_cache(maxsize=64)
def _signal_history(sym: str, hour: int) -> dict:
    if sym.endswith("X_USDT_PERP"):
        tk = sym[:-11]
        F = frames([tk, "SPY"])
        if tk not in F or "SPY" not in F:
            return {"trades": [], "summary": {}, "scope": "none"}
        return {**plans.us_history(F[tk], F["SPY"].c), "scope": "us"}
    base = sym.split("_")[0]
    if not sym.endswith("_PERP") or base not in radar.PLAN_COINS:
        return {"trades": [], "summary": {}, "scope": "none"}
    return {**plans.crypto_history(_kline_long(sym, hour), _kline_long("BTC_USDT_PERP", hour), is_btc=base == "BTC"), "scope": "crypto"}


@app.get("/api/signal-history")
def signal_history(sym: str):
    """The system's own rules replayed on this market's daily bars (research-style fills): where its plans would have
    started and ended, with each outcome. Cached an hour."""
    if not SYM_RE.match(sym):
        raise HTTPException(422, "代號格式不正確")
    return _pionex(_signal_history, sym, int(time.time() // 3600))


@app.get("/api/live")
async def live(request: Request, after: int = 0):
    """Server-sent events: the live board every second, and new alerts the moment they fire."""
    async def gen():
        yield "retry: 3000\n\n"
        v, aid = -1, after
        while not await request.is_disconnected():
            if radar.LIVE["v"] != v:
                v = radar.LIVE["v"]
                yield f"event: live\ndata: {radar.LIVE['json']}\n\n"
            if new := radar.recent(aid):
                aid = new[-1]["id"]
                yield f"event: alert\ndata: {json.dumps(new, ensure_ascii=False)}\n\n"
            await asyncio.sleep(1)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


class PriceAlertIn(BaseModel):
    sym: str = Field(max_length=32)
    px: float = Field(gt=0)
    note: str = Field("", max_length=60)


@app.get("/api/price-alerts")
def get_price_alerts():
    return {"alerts": radar.price_alerts()}


@app.post("/api/price-alerts")
def post_price_alert(q: PriceAlertIn):
    if not SYM_RE.match(q.sym):
        raise HTTPException(422, "代號格式不正確")
    try:
        return radar.add_price_alert(q.sym, q.px, note=q.note)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.delete("/api/price-alerts/{aid}")
def delete_price_alert(aid: int):
    if not radar.del_price_alert(aid):
        raise HTTPException(404, "找不到這個提醒")
    return {"ok": True}


@app.put("/api/radar/config")
def radar_config(q: RadarCfg):
    try:
        return radar.set_cfg(q.mac, q.ntfy, q.push, q.quiet)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.post("/api/radar/test")
def radar_test():
    c = radar.cfg()
    if not (c["mac"] or c["ntfy"]):
        raise HTTPException(400, "還沒有開啟任何通知管道")
    return radar.send({"level": "action", "title": "測試通知", "body": "Ora Probata 即時雷達的通知管道運作正常。"}, c)
