"""即時雷達: two loops. Every SCAN seconds a REST pass over every Pionex perp and spot pair (movers, funding, accounts,
the price at which each running strategy would change its position at the next close). Every FAST second a pass over
the WebSocket stream (stream.py) for the main universe: shocks within seconds, instant trigger crossings, the live board.

Alerts go to the in-app feed (data/alerts.jsonl), macOS Notification Center, and an optional phone push through ntfy.sh
(off until a topic is set on the page). Settings: data/radar.json. Requests: 2 per scan plus 3 every SLOW seconds."""
import json
import logging
import math
import os
import re
import subprocess
import threading
import time
import urllib.request
from collections import deque
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from . import bots
from . import news as events
from . import engine as E
from . import fund
from . import paper as P
from . import plans
from . import review
from . import stream

log = logging.getLogger("quantdesk.radar")
DIR = Path(__file__).parent.parent / "data"
LOG, CFG, CALIB, OUTCOMES = DIR / "alerts.jsonl", DIR / "radar.json", DIR / "calib.jsonl", DIR / "outcomes.jsonl"
PRICE = DIR / "price_alerts.json"  # the user's own price alerts, set from the chart
BEAT, DOWN = DIR / "heartbeat", DIR / "downtime.jsonl"
MKT = DIR / "market_record.json"  # the live rules replayed on the market's last year, weekly  # the radar is alive / when it was not (server off, Mac asleep)
HORIZONS = (900, 3600, 14400, 86400)  # how each directional alert is scored: 15 minutes, 1, 4 and 24 hours later
FLIP_PUSH = 0.6  # push a pending flip once its calibrated odds say it comes true at least 6 times in 10
# Raw close-odds vs how often the vote really changed, replaying ~104 days of 15-minute Pionex bars on the fund's
# 15 coins (148,320 predictions, research r5/calib.py, 2026-10-25). Raw odds run hot between 10% and 60%.
CALIB_KNOTS = ((0.0, 0.0), (0.007, 0.008), (0.117, 0.088), (0.294, 0.206), (0.491, 0.425), (0.689, 0.708),
               (0.873, 0.875), (0.991, 0.986), (1.0, 1.0))
CALIB_HIST = {"n": 148320, "days": 1545, "brier": 0.081, "base": 0.140, "oos_push": 0.824,  # fit Jul-Aug, pushes Sep-Oct
              "bins": [(0.6, 0.8, 0.689, 0.708), (0.8, 0.95, 0.873, 0.875), (0.95, 1.0, 0.991, 0.986), (0.2, 0.4, 0.294, 0.206)]}
# What 15-minute shocks did next (z >= 4, research r5/shock.py, 41 markets, 2026-07-14..10-24): continuation odds
# 1 hour later ~45% for crypto, ~48% for US stock perps; none of it significant. Shock alerts are risk notices.
SHOCK_CONT_1H = {"c": 0.45, "s": 0.48, "t": 0.48}
SCAN, SLOW, FAST = 20, 300, 1.0  # seconds: REST book scan / 24h stats + funding refresh / stream pass
COOL = 3600  # one alert key fires at most once an hour
LIQ_PERP, LIQ_SPOT = 2e6, 5e4  # USDT turnover in 24h for a market to count as liquid
DD_STEPS = (0.05, 0.10, 0.15, 0.20, 0.25, 0.30)
LEVELS = ("critical", "action", "watch", "info")
DEFAULT = {"mac": True, "ntfy": "", "push": ["critical", "action"], "quiet": None}  # quiet: [from_hour, to_hour] local time
TOPIC_RE = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
NTFY = "https://ntfy.sh"
PUSH_PER_HOUR = 20  # phone/desktop pushes; critical alerts always go through
UTC = ZoneInfo("UTC")
VOTE = {1.0: "強多", 0.333: "偏多", -0.333: "偏空", -1.0: "強空"}
SIDE = {1.0: "做多", 0.0: "空手", -1.0: "做空"}
KIND_LABEL = {"flip": "翻轉預告", "shock": "急漲急跌", "gap": "盤外跳空", "market": "全市場急變", "fill": "成交", "risk": "回撤",
              "rebal": "換股預告", "funding": "資金費", "preclose": "收盤前預告", "digest": "早安摘要", "review": "每週檢討", "daily": "每日復盤",
              "plan": "交易計畫", "price": "到價提醒", "health": "系統健康", "event": "公司事件"}

LOCK = threading.RLock()
ALERTS: deque = deque(maxlen=500)
SNAPS: deque = deque(maxlen=130)  # (epoch s, {symbol: mid}) once a minute: two hours of history
S = {"snap": {}, "stats": {}, "funding": {}, "ivl": {}, "slow_t": 0.0, "legs": {}, "seen": {}, "dd": {}, "fired": {},
     "pushes": deque(maxlen=PUSH_PER_HOUR), "next_id": 1, "q": {}, "ST": None, "held": {}, "ref": {},
     "outcomes": {}, "knots": CALIB_KNOTS, "trend": {}}
LIVE = {"v": 0, "json": "{}"}  # the live board for /api/live, rebuilt every FAST seconds


def short(sym: str) -> str:
    return sym.replace("_USDT_PERP", "").replace("_USDT", "")


# ---------------------------------------------------------------- settings
def cfg() -> dict:
    try:
        return DEFAULT | json.loads(CFG.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return dict(DEFAULT)


def set_cfg(mac: bool, ntfy: str, push: list, quiet: list | None = None) -> dict:
    ntfy = ntfy.strip()
    if ntfy and not TOPIC_RE.match(ntfy):
        raise ValueError("ntfy 頻道名稱只能用英數字、底線、連字號，長度 6 到 64")
    if quiet is not None and not (len(quiet) == 2 and all(isinstance(h, int) and 0 <= h <= 23 for h in quiet) and quiet[0] != quiet[1]):
        raise ValueError("勿擾時段要是兩個不同的整點（0 到 23）")
    c = {"mac": bool(mac), "ntfy": ntfy, "push": [x for x in LEVELS if x in push], "quiet": quiet}
    DIR.mkdir(exist_ok=True)
    CFG.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    return c


# ---------------------------------------------------------------- alerts and delivery
def load_log():
    """Reload the feed after a restart; also re-arms cooldowns so a restart does not repeat alerts."""
    with LOCK:
        try:
            lines = LOG.read_text(encoding="utf-8").splitlines()[-500:]
        except FileNotFoundError:
            return
        tmp = LOG.with_suffix(".tmp")  # keep the file short, swapped in whole
        tmp.write_text("".join(x + "\n" for x in lines), encoding="utf-8")
        os.replace(tmp, LOG)
        for line in lines:
            try:
                a = json.loads(line)
                t = datetime.fromisoformat(a["t"]).timestamp()
            except (ValueError, KeyError, TypeError):
                continue  # a line cut short by a crash mid-write
            ALERTS.append(a)
            S["fired"][a.get("key", "")] = t
        S["next_id"] = ALERTS[-1]["id"] + 1 if ALERTS else 1
        try:
            for line in OUTCOMES.read_text(encoding="utf-8").splitlines():
                try:
                    o = json.loads(line)
                    S["outcomes"][(o["id"], o["h"])] = o
                except (ValueError, KeyError, TypeError):
                    continue
        except FileNotFoundError:
            pass
        S["knots"] = learn_knots()


def alert(level: str, kind: str, title: str, body: str, key: str, now: float | None = None, push: bool = True, cool: float = COOL,
          sym: str | None = None, side: int = 0, px: float | None = None, plan: dict | None = None):
    """Record an alert unless the same key fired within `cool` seconds, then push it to the enabled channels.
    Directional alerts (sym, side = +1 up / -1 down, px) are scored later against what the price really did;
    sym alone only links the chart. plan: the trade plan behind the alert, for the page."""
    now = now or time.time()
    with LOCK:
        if key in S["fired"] and now - S["fired"][key] < cool:
            return None
        S["fired"][key] = now
        a = {"id": S["next_id"], "t": datetime.fromtimestamp(now, UTC).isoformat(timespec="seconds"), "level": level,
             "kind": kind, "title": title, "body": body, "key": key, **({"sym": sym} if sym else {}),
             **({"side": side, "px": px} if sym and side and px else {}), **({"plan": plan} if plan else {})}
        S["next_id"] += 1
        ALERTS.append(a)
        DIR.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
        c = cfg()
        due = push and level in c["push"] and (level == "critical" or (not quiet_now(c, now) and
                                                                        (len(S["pushes"]) < PUSH_PER_HOUR or now - S["pushes"][0] > 3600)))
        if due:
            S["pushes"].append(now)
    if due:
        threading.Thread(target=send, args=(a, c), daemon=True).start()
    return a


def quiet_now(c: dict, now: float) -> bool:
    """Inside the do-not-disturb hours (this machine's local time; the window may wrap past midnight)."""
    if not c.get("quiet"):
        return False
    a, b, h = c["quiet"][0], c["quiet"][1], datetime.fromtimestamp(now).hour
    return a <= h < b if a < b else h >= a or h < b


def _applescript(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def send(a: dict, c: dict) -> dict:
    """Deliver one alert to every enabled channel; returns per-channel errors (empty string = delivered)."""
    out = {}
    if c.get("mac"):
        try:
            sound = ' sound name "Glass"' if a["level"] in ("critical", "action") else ""
            subprocess.run(["osascript", "-e", f"display notification {_applescript(a['body'])} with title "
                                               f"{_applescript('Ora Probata')} subtitle {_applescript(a['title'])}{sound}"],
                           timeout=10, capture_output=True, check=True)
            out["mac"] = ""
        except Exception as e:  # not on a Mac, or notifications blocked
            out["mac"] = str(e)
    if c.get("ntfy"):
        try:
            body = {"topic": c["ntfy"], "title": a["title"], "message": a["body"],
                    "priority": {"critical": 5, "action": 4, "watch": 3}.get(a["level"], 2),
                    "tags": [{"critical": "rotating_light", "action": "bell", "watch": "eyes"}.get(a["level"], "information_source")],
                    **({"click": os.environ["QD_URL"]} if os.environ.get("QD_URL") else {})}  # tap opens the radar page
            req = urllib.request.Request(NTFY, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).read()
            out["ntfy"] = ""
        except Exception as e:
            out["ntfy"] = str(e)
    for k, v in out.items():
        if v:
            log.warning("alert channel %s failed: %s", k, v)
    return out


def recent(after: int = 0, n: int = 200) -> list:
    with LOCK:
        return [a for a in ALERTS if a["id"] > after][-n:]


# ---------------------------------------------------------------- market data
def books() -> dict:
    """Best bid/ask for every Pionex perp and spot pair (2 requests); same shape as fund.quotes()."""
    q = {}
    for typ in ("PERP", "SPOT"):
        for x in P._get(f"/market/bookTickers?type={typ}")["tickers"]:
            bid, ask = float(x["bidPrice"] or 0), float(x["askPrice"] or 0)  # empty book: ""
            if bid > 0 and ask > 0:
                q[x["symbol"]] = {"bid": bid, "ask": ask, "mid": (bid + ask) / 2, "spread": (ask - bid) / ((ask + bid) / 2)}
    return q


def _steps():
    """Order size steps of every Pionex perp, for plan quantities (once a day)."""
    day = time.strftime("%Y-%m-%d")
    if S.get("steps_day") == day:
        return
    for x in P._get("/common/symbols?type=PERP")["symbols"]:
        try:
            plans.STEPS[x["symbol"]] = float(x.get("baseStep") or 0)
        except (TypeError, ValueError):
            pass
    S["steps_day"] = day


WEEKEND_DIR = Path(__file__).parent.parent / "data" / "weekend_5m"


def save_weekend(now: float):
    """Mondays after 10:00 New York, once: the weekend just gone in 5-minute candles for every stock perp, kept under
    data/weekend_5m/. Pionex serves 5-minute history for about a month only, and the weekend fade is the signal that most
    needs more weekends to be tested on (research/r3e). Runs in its own thread, paced well under the rate limit."""
    t = datetime.fromtimestamp(now, P.ET)
    mon = t.date() - timedelta(days=t.weekday())  # the latest weekend that is over (Monday 09:00), caught up later in the week
    if t.weekday() == 0 and t.hour < 10:
        mon -= timedelta(days=7)
    out = WEEKEND_DIR / f"{mon.isoformat()}.pkl"
    if out.exists() or S.get("wk_saving"):
        return
    S["wk_saving"] = True

    def run():
        try:
            end = datetime(mon.year, mon.month, mon.day, 9, 0, tzinfo=P.ET)
            syms = [s for s in S.get("stats", {}) if s.endswith("X_USDT_PERP")]
            data = {}
            for s in syms:
                bars = {}
                for e in (end, end - timedelta(hours=41, minutes=35)):  # Saturday ~15:25 -> Monday 09:00, then the hours before
                    try:
                        ks = P._get(f"/market/klines?symbol={s}&interval=5M&limit=500&endTime={int(e.timestamp() * 1000)}")["klines"]
                        bars.update({k["time"]: (float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"])) for k in ks})
                    except (OSError, RuntimeError):
                        pass
                    time.sleep(0.4)
                if bars:
                    data[s] = bars
            if data:  # nothing fetched (an outage): try again on the next pass
                WEEKEND_DIR.mkdir(parents=True, exist_ok=True)
                pd.to_pickle(data, out)
            log.info("weekend candles saved: %s perps -> %s", len(data), out.name)
        except Exception as e:  # a missed weekend is only a smaller sample
            log.warning("weekend candles failed: %s", e)
        finally:
            S["wk_saving"] = False
    threading.Thread(target=run, daemon=True, name="weekend-5m").start()


def _daily(sym: str, pages: int = 2) -> list:
    """Pionex daily candles [t, o, h, l, c, v], oldest first, up to pages x 500."""
    out, end = {}, None
    for _ in range(pages):
        ks = P._get(f"/market/klines?symbol={sym}&interval=1D&limit=500" + (f"&endTime={end}" if end else ""))["klines"]
        out.update({k["time"]: [k["time"], float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"]), float(k["volume"])] for k in ks})
        if len(ks) < 500:
            break
        end = min(k["time"] for k in ks) - 1
        time.sleep(0.3)
    return [out[t] for t in sorted(out)]


def market_record(now: float, us_fn=None, earn_fn=None):
    """Weekly, in its own thread: each live rule replayed on the market's last year (plans.crypto_history on every plan
    coin's Pionex daily candles, plans.us_history and plans.pead_history on the US frames, plans.weekend_trade on the
    archived weekends), by signal. How each signal is doing in the market
    right now, on many more trades than the live record will have for years: shown next to the research figures (the
    record table, the weekly review) and flagged when below the research's 95% band. No rule changes itself on it."""
    if S.get("mkt_busy"):
        return
    if "mkt_rec" not in S:
        try:
            S["mkt_rec"] = json.loads(MKT.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            S["mkt_rec"] = None
        plans.MARKET = (S["mkt_rec"] or {}).get("rows") or {}  # tickets quote it
    if S["mkt_rec"] and now - S["mkt_rec"].get("t", 0) < 7 * 86400:
        return
    S["mkt_busy"] = True

    def run():
        try:
            since, rets = (now - 365 * 86400) * 1000, {}
            btc = _daily("BTC_USDT_PERP")
            for c in PLAN_COINS:
                try:
                    bars = btc if c == "BTC" else _daily(f"{c}_USDT_PERP")
                except (OSError, RuntimeError):
                    continue
                for t in plans.crypto_history(bars, btc, is_btc=c == "BTC")["trades"]:
                    if t.get("ret") is not None and t["ts"] >= since:
                        rets.setdefault(f"{t['kind']}{t['grade']}", []).append(t["ret"])
                time.sleep(0.3)
            F = (us_fn() or {}) if us_fn else {}
            names = us_tickers(F) if F.get("SPY") is not None else []
            for tk, _ in names:
                for t in plans.us_history(F[tk], F["SPY"].c)["trades"]:
                    if t.get("ret") is not None and t["t0"] >= since:
                        rets.setdefault("rsi2", []).append(t["ret"])
            E = (earn_fn() or {}) if earn_fn and names else {}
            for tk, _ in names:  # earnings gaps: the report times Yahoo still lists (about the last year)
                for t in plans.pead_history(F[tk], E.get(tk) or ()):
                    if t["t0"] >= since:
                        rets.setdefault("pead", []).append(t["ret"])
            for arch in sorted(WEEKEND_DIR.glob("*.pkl")):  # the weekend fade on the weekends the server archived
                mon = datetime.fromisoformat(arch.stem).replace(hour=9, tzinfo=P.ET)
                if mon.timestamp() * 1000 < since:
                    continue
                W = pd.read_pickle(arch)
                for tk, s in names:
                    c = F[tk].c.dropna()
                    fri = c[c.index < pd.Timestamp(mon.date()) - pd.Timedelta(days=2)]
                    if s in W and len(fri) and (pd.Timestamp(mon.date()) - fri.index[-1]).days <= 4:
                        if t := plans.weekend_trade(W[s], float(fri.iloc[-1]), mon):
                            rets.setdefault("weekend", []).append(t["ret"])
            rows = {}
            for k, xs in rets.items():
                R = plans.EXPECT.get(k)
                if not R:
                    continue
                exp, half, avg = plans.RECENT.get(k, (0, 0, R["avg"]))[2], 1.96 * R["sd"] / math.sqrt(len(xs)), float(sum(xs) / len(xs))
                rows[k] = {"name": f"{R['name']} {R['grade']} 級" if k.startswith(("trend", "cdip")) else R["name"], "n": len(xs),
                           "win": float(sum(x > 0 for x in xs) / len(xs)), "avg": avg, "exp_avg": exp, "band": [exp - half, exp + half],
                           "weak": bool(avg < exp - half)}
            rec = {"t": now, "days": 365, "coins": len(PLAN_COINS), "stocks": len(names), "weekends": len(list(WEEKEND_DIR.glob("*.pkl"))), "rows": rows}
            DIR.mkdir(exist_ok=True)
            tmp = MKT.with_suffix(".tmp")
            tmp.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, MKT)
            S["mkt_rec"], plans.MARKET = rec, rows
            log.info("market record: %s", {k: (r["n"], round(r["avg"], 4)) for k, r in rows.items()})
        except Exception as e:  # tried again on the next slow pass
            log.warning("market record failed: %s", e)
        finally:
            S["mkt_busy"] = False
    threading.Thread(target=run, daemon=True, name="market-record").start()


def _slow(now: float):
    try:
        _steps()
    except Exception as e:  # quantities fall back to unrounded sizes
        log.warning("symbol steps failed: %s", e)
    st = {}
    for typ in ("PERP", "SPOT"):
        for x in P._get(f"/market/tickers?type={typ}")["tickers"]:
            o, c, hi, lo = (float(x[k] or 0) for k in ("open", "close", "high", "low"))
            st[x["symbol"]] = {"chg": c / o - 1 if o > 0 else 0.0, "open": o, "amount": float(x["amount"] or 0),
                               "dvol": max(0.6 * math.log(hi / lo), 0.012) if hi > 0 and lo > 0 else None}  # Parkinson daily vol, floored
    nf = {}
    for x in P._get("/market/indexes")["indexes"]:
        s, t = x["symbol"], int(x["nextFundingTime"] or 0)
        old = S["funding"].get(s, {}).get("next")
        if old and t > old:  # a print just passed: the step is the funding interval
            S["ivl"][s] = (t - old) / 3.6e6
        nf[s] = {"rate": float(x["nextFundingRate"] or 0), "next": t}
    S["stats"], S["funding"], S["slow_t"] = st, nf, now
    save_weekend(now)  # after the stats: they list the stock perps


def _learn_intervals(want: list, budget: int = 4):
    """Funding interval (hours) from the last prints, a couple of symbols per scan, most interesting first."""
    for s in [x for x in want if x not in S["ivl"]][:budget]:
        try:
            ts = sorted(r["fundingTime"] for r in P._get(f"/market/fundingRates?symbol={s}&limit=4")["rates"])
            if len(ts) >= 2:
                S["ivl"][s] = float(np.median(np.diff(ts))) / 3.6e6
        except Exception:
            S["ivl"][s] = 8.0  # ponytail: assume the common 8h when the history is not available


def ann_funding(s: str) -> float | None:
    f, h = S["funding"].get(s), S["ivl"].get(s)
    return f["rate"] * 8760 / h if f and h else None


def move(sym: str, q: dict, now: float, minutes: float):
    """(return over the last `minutes`, z-score against the symbol's daily vol), or (None, None) while warming up."""
    old = next((m for t, m in reversed(SNAPS) if now - t >= minutes * 60 - 30), None)
    if old is None or sym not in old or sym not in q:
        return None, None
    r = q[sym]["mid"] / old[sym] - 1
    dv = S["stats"].get(sym, {}).get("dvol")
    return r, (r / (dv * math.sqrt(minutes / 1440)) if dv else None)


# ---------------------------------------------------------------- learning: how did the alerts play out?
def _close_at(sym: str, t: float):
    """Close of the 1-minute bar that contains t (Pionex returns bars opening at or before endTime, newest first)."""
    ks = P._get(f"/market/klines?symbol={sym}&interval=1M&endTime={int(t * 1000)}&limit=1")["klines"]
    return float(ks[0]["close"]) if ks else None


def score_alerts(now: float | None = None, budget: int = 8):
    """Fill in each directional alert's move 15 minutes, 1, 4 and 24 hours later, in the alert's direction
    (positive = the alert was right). Exact prices from 1-minute klines, so a restart loses nothing."""
    now = now or time.time()
    with LOCK:
        todo = [a for a in ALERTS if a.get("side")]
    for a in todo:
        t0 = datetime.fromisoformat(a["t"]).timestamp()
        for h in HORIZONS:
            if (a["id"], h) in S["outcomes"] or now < t0 + h + 90:
                continue
            if budget <= 0:
                return
            budget -= 1
            try:
                p1 = _close_at(a["sym"], t0 + h)
            except Exception:
                return  # network trouble: try again next round
            if not p1:
                continue
            o = {"id": a["id"], "kind": a["kind"], "h": h, "r": a["side"] * (p1 / a["px"] - 1)}
            S["outcomes"][(a["id"], h)] = o
            with OUTCOMES.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(o) + "\n")


def _calib_rows() -> list:
    try:
        return [json.loads(x) for x in CALIB.read_text(encoding="utf-8").splitlines()]
    except FileNotFoundError:
        return []


def learn_knots(rows: list | None = None, min_bars: int = 300, prior: float = 30.0) -> tuple:
    """Calibration map from raw close-odds to how often flips really happened, refit from the live record
    (data/calib.jsonl). The predictions of one leg's bar all share that bar's outcome, so evidence is counted in bars:
    the live map takes over from the historical replay's (148,320 predictions) only after min_bars of them (about three
    weeks), and each bin is still pulled toward the historical map by `prior` bars' weight, so a few quiet days cannot
    switch the flip warnings off. Equal-count bins, forced monotone."""
    rows = rows if rows is not None else _calib_rows()
    if len(rows) < min_bars:
        return CALIB_KNOTS
    p, f, w = np.array([(p, float(r["flipped"]), 1 / len(r["ps"])) for r in rows for _, _, p in r["ps"]]).T
    edges = np.unique(np.quantile(p, np.linspace(0, 1, 9)))  # ties share a bin
    idx = np.clip(np.searchsorted(edges, p, side="right") - 1, 0, max(len(edges) - 2, 0))
    hx, hy = zip(*CALIB_KNOTS)
    xs, ys = [], []
    for i in np.unique(idx):
        m = idx == i
        x, nb = float(np.average(p[m], weights=w[m])), float(w[m].sum())
        xs.append(x)
        ys.append((nb * float(np.average(f[m], weights=w[m])) + prior * float(np.interp(x, hx, hy))) / (nb + prior))
    ys = np.maximum.accumulate(ys)
    return ((0.0, 0.0), *((x, float(y)) for x, y in zip(xs, ys) if 0 < x < 1), (1.0, 1.0))


def calibrated(p: float) -> float:
    xs, ys = zip(*S["knots"])
    return float(np.interp(p, xs, ys))


def scorecard() -> dict:
    """Hit rate and average move per alert kind and horizon, plus how well the flip odds were calibrated."""
    kinds = {}
    for o in S["outcomes"].values():
        k = kinds.setdefault(o["kind"], {h: [] for h in HORIZONS})
        k[o["h"]].append(o["r"])
    table = [{"kind": k, "h": h, "n": len(v), "hit": sum(x > 0 for x in v) / len(v), "avg": float(np.mean(v))}
             for k, hs in kinds.items() for h, v in hs.items() if v]
    pts = [(p, r["flipped"]) for r in _calib_rows() for _, tau, p in r["ps"]]
    bins = []
    for lo in (0.0, 0.2, 0.4, 0.6, 0.8):
        b = [(p, f) for p, f in pts if lo <= p < lo + 0.2 or (lo == 0.8 and p == 1.0)]
        if b:
            bins.append({"lo": lo, "n": len(b), "pred": float(np.mean([p for p, _ in b])), "real": float(np.mean([f for _, f in b]))})
    brier = float(np.mean([(p - f) ** 2 for p, f in pts])) if pts else None
    return {"table": table, "calib": bins, "brier": brier, "samples": len(pts), "bars": len(_calib_rows()), "flip_push": FLIP_PUSH,
            "hist": CALIB_HIST, "live_map": S["knots"] is not CALIB_KNOTS, "shock_cont": SHOCK_CONT_1H}


# ---------------------------------------------------------------- time helpers
# NYSE full-day holidays: plans that hold for N sessions must not count them (an earnings gap held "15 sessions" across
# Thanksgiving left a day early before this). ponytail: hand-kept list, extend each year (2029+ missing).
US_HOLIDAYS = [
    "2024-01-01", "2024-01-15", "2024-02-19", "2024-03-29", "2024-05-27", "2024-06-19", "2024-07-04", "2024-09-02", "2024-11-28", "2024-12-25",
    "2025-01-01", "2025-01-09", "2025-01-20", "2025-02-17", "2025-04-18", "2025-05-26", "2025-06-19", "2025-07-04", "2025-09-01", "2025-11-27", "2025-12-25",
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25", "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31", "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19", "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25"]


def us_session_end(d, n: int) -> datetime:
    """16:00 New York on the n-th US session after day d (weekends and NYSE holidays skipped)."""
    day = np.busday_offset(d, n, roll="forward", holidays=US_HOLIDAYS).astype(object)
    return datetime.combine(day, datetime.min.time()).replace(hour=16, tzinfo=P.ET)


def us_open(now: datetime) -> bool:
    t = now.astimezone(P.ET)
    return t.weekday() < 5 and 570 <= t.hour * 60 + t.minute < 960 and t.strftime("%Y-%m-%d") not in US_HOLIDAYS


def next_close(session: str, now: datetime) -> datetime:
    if session == "utc":
        return datetime.combine(now.astimezone(UTC).date() + timedelta(days=1), datetime.min.time(), UTC)
    t = now.astimezone(P.ET)
    d = t.replace(hour=16, minute=0, second=0, microsecond=0)
    if t >= d:
        d += timedelta(days=1)
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


# ---------------------------------------------------------------- watchers
def states() -> dict:
    """Every paper account's saved state, read once per scan."""
    return {"fund": fund.load(), "paper": P.load(), "bots": {b: bots.load(b) for b in E.BOTS}}


def _legs(ST: dict, cr_fn, bot_fn, now: datetime) -> list:
    """Every rule the paper accounts run, with its completed closes and the Pionex market it trades."""
    out = []
    st = ST["fund"]
    if st:
        K = cr_fn()
        if fund._complete_cr(K):
            C = fund._crypto_frame(K[K.index < pd.Timestamp(now.astimezone(UTC).date())])
            for c in E.CRYPTO:
                s = fund.PERP[c]
                out.append({"id": f"fund:{c}", "acct": "多策略組合", "name": c, "sym": s, "rule": E.crypto_vote, "c": C[c].dropna(),
                            "session": "utc", "vote": True, "qty": st["perp"].get(s, {}).get("qty", 0.0)})
    for b, cfg_ in E.BOTS.items():
        st = ST["bots"][b]
        if not st:
            continue
        c = bot_fn(cfg_["data"])
        if c is None or len(c) < 220:
            continue
        rule = cfg_["rule"]
        out.append({"id": f"bot:{b}", "acct": cfg_["name"], "name": short(cfg_["symbol"]), "sym": cfg_["symbol"],
                    "rule": (lambda x, r=rule: np.sign(r(x))), "c": bots.completed(c.dropna(), cfg_["session"], now),
                    "session": cfg_["session"], "vote": False, "qty": st["qty"]})
    return out


def _reading(x: float, vote: bool) -> str:
    return VOTE.get(round(x, 3), f"{x:+.2f}") if vote else SIDE.get(x, f"{x:+.0f}")


def _phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def close_odds(px: float, lo: float | None, hi: float | None, sigma: float, tau: float) -> float:
    """P(the next close lands between lo and hi) for a driftless lognormal with daily vol sigma over tau days."""
    s = max(sigma, 1e-6) * math.sqrt(max(tau, 1e-6))
    return (_phi(math.log(hi / px) / s) if hi else 1.0) - (_phi(math.log(lo / px) / s) if lo else 0.0)


def tau_days(session: str, now: datetime) -> float:
    """Variance time left until the next close, in days: calendar time for crypto; for US stocks the rest of today's
    session, or a whole day while the market is shut (the overnight or weekend move lands in the next close)."""
    if session == "utc":
        return max((next_close("utc", now) - now).total_seconds() / 86400, 1e-4)
    t = now.astimezone(P.ET)
    return max((960 - (t.hour * 60 + t.minute)) / 390, 1e-4) if us_open(t) else 1.0


def _calibrate(leg: str, cache: dict, new_held: float):
    """A leg's bar just closed: log whether the signal really changed next to the odds we gave it during the day."""
    if not cache.get("ps"):
        return
    rec = {"leg": leg, "bar": cache["bar"], "flipped": abs(new_held - cache["held"]) > 1e-9, "ps": cache["ps"][-48:]}
    DIR.mkdir(exist_ok=True)
    with CALIB.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    S["knots"] = learn_knots()


def triggers(ST: dict, q: dict, cr_fn, bot_fn, now: datetime) -> list:
    rows = []
    with LOCK:  # the scan and the stream pass both land here
        for L in _legs(ST, cr_fn, bot_fn, now):
            if L["sym"] not in q or len(L["c"]) < 220:
                continue
            px, bar = q[L["sym"]]["mid"], L["c"].index[-1].strftime("%Y-%m-%d")
            held = float(L["rule"](L["c"]).iloc[-1])
            cache = S["legs"].get(L["id"])
            if cache and cache["bar"] != bar:
                _calibrate(L["id"], cache, held)
            if not cache or cache["bar"] != bar or not cache["lo"] <= px <= cache["hi"]:
                f = E.flip_levels(L["rule"], L["c"], px)
                cache = {"bar": bar, "sym": L["sym"], "held": held, "f": f, "ps": cache["ps"] if cache and cache["bar"] == bar else [],
                         "lo": f.get("down", {}).get("px", px * 0.7), "hi": f.get("up", {}).get("px", px * 1.3)}
                S["legs"][L["id"]] = cache
            f, live = cache["f"], cache["f"]["now"]
            sigma, tau = float(np.log(L["c"]).diff().iloc[-30:].std()), tau_days(L["session"], now)
            lo, hi = f.get("down", {}).get("px"), f.get("up", {}).get("px")
            # odds the close leaves today's signal changed: a crossing already made sticks unless the close falls back
            # through the level just crossed; otherwise it needs the close to cross the nearest level
            if live > held + 1e-9:
                p = close_odds(px, lo, None, sigma, tau)
            elif live < held - 1e-9:
                p = close_odds(px, None, hi, sigma, tau)
            else:
                p = 1 - close_odds(px, lo, hi, sigma, tau)
            if not cache["ps"] or time.time() - cache["ps"][-1][0] >= 900:
                cache["ps"].append((round(time.time()), round(tau, 4), round(p, 4)))  # raw odds: the record refits the map
            p = calibrated(p)
            side = lambda k: {**f[k], "dist": f[k]["px"] / px - 1, "to_txt": _reading(f[k]["to"], L["vote"])} if k in f else None
            row = {"id": L["id"], "acct": L["acct"], "name": L["name"], "sym": L["sym"], "px": px, "bar": bar,
                   "held": held, "live": live, "held_txt": _reading(held, L["vote"]), "live_txt": _reading(live, L["vote"]),
                   "up": side("up"), "down": side("down"), "pos": "多" if L["qty"] > 0 else "空" if L["qty"] < 0 else "無",
                   "closes": next_close(L["session"], now).isoformat(timespec="minutes"), "p": p, "sigma": sigma, "tau": tau}
            row["near"] = min([abs(x["dist"]) for x in (row["up"], row["down"]) if x] or [1.0])
            rows.append(row)
            if abs(live - held) > 1e-9:
                when = f"下一次日線收盤（本地 {next_close('utc', now).astimezone():%H:%M}）" if L["session"] == "utc" else "下一次美股收盤"
                sure = p >= FLIP_PUSH  # below it the move is too likely to undo itself before the close: feed only
                alert("action" if sure else "watch", "flip", f"{L['acct']}・{L['name']} 訊號將改變",
                      f"若{when}在現價 {px:,.4g}：{row['held_txt']} → {row['live_txt']}，依目前波動估計收盤時仍維持的機率約 {p:.0%}。"
                      "收盤後系統會自動調整部位。" + (preview(L["sym"], L["name"], live, px) if L["vote"] else ""),
                      key=f"flip:{L['id']}:{bar}:{live:+.3f}:{int(sure)}", cool=2 * 86400, push=sure,
                      sym=L["sym"], side=1 if live > held else -1, px=px)
    rows.sort(key=lambda r: (abs(r["live"] - r["held"]) < 1e-9, -r["p"]))
    preclose(rows, now)
    return rows


def preview(sym: str, name: str, live: float, px: float) -> str:
    """One line: the trend plan a full vote would open if the close confirms it (empty when it would not)."""
    tr, btc = S["trend"].get(sym), S["trend"].get("BTC_USDT_PERP", {})
    side = 1 if live >= 1 - 1e-9 else -1 if live <= -1 + 1e-9 else 0
    if not tr or not side or "up200" not in btc or (side > 0) != btc["up200"]:
        return ""
    grade = "C" if side < 0 else "A" if tr.get("dd90", -1) > -0.2 else "B"
    p = plans.trend_plan(sym, name, grade, px, tr["atr"], max(tr["trig"]) if side > 0 else min(tr["trig"]))
    return (f"\n收盤確認後可能出現「{p['stats']['name']}」計畫（等級看收盤成交量）：{'做多' if side > 0 else '做空'}約 {plans.fmt(px)}、停損 {plans.fmt(p['stop'])}、"
            f"收盤{'跌破' if side > 0 else '站上'}約 {plans.fmt(p['exit'])} 出場、倉位約本金 {p['pct']:.0%}。")


def preclose(rows: list, now: datetime, window: float = 1800):
    """Half an hour before each close, one digest of what the strategies are about to change and how likely it is."""
    for session, label in (("utc", f"加密貨幣日線（本地 {next_close('utc', now).astimezone():%H:%M}）"), ("us", "美股")):
        close = next_close(session, now)
        left = (close - now).total_seconds()
        legs = [r for r in rows if (r["closes"] == close.isoformat(timespec="minutes")) and (r["p"] >= 0.4 or abs(r["live"] - r["held"]) > 1e-9)]
        if not 0 < left <= window or (session == "us" and not us_open(now)):
            continue
        body = "；".join(f"{r['name']}（{r['acct']}）{r['held_txt']} → {r['live_txt'] if abs(r['live'] - r['held']) > 1e-9 else '可能改變'}，機率 {r['p']:.0%}"
                         for r in sorted(legs, key=lambda r: -r["p"])) or "目前沒有部位接近觸發價，預計不會調整。"
        new, outs = pending_plans(session), pending_exits(session)
        if new:
            body += "\n現價收盤就會出現的新計畫：" + "；".join(new) + "。可以在收盤前後進場，收盤確認後會再通知完整計畫。"
        if outs:
            body += "\n現價收盤就會出場的計畫：" + "；".join(outs) + "。收盤確認後會再通知。"
        alert("action", "preclose", f"{label}收盤前 {left / 60:.0f} 分鐘：{'預計調整 ' + str(sum(r['p'] >= 0.5 for r in legs)) + ' 個部位' if legs else '預計不調整'}"
              + (f"，{len(new)} 個新計畫" if new else ""), body, key=f"preclose:{session}:{close.isoformat(timespec='minutes')}", cool=2 * 86400)


def pending_plans(session: str) -> list:
    """Markets whose live price already sits where the coming close would start a plan."""
    out = []
    if session == "utc":
        btc = S["trend"].get("BTC_USDT_PERP", {})
        if "up200" not in btc:
            return out
        for c in PLAN_COINS:
            s = f"{c}_USDT_PERP"
            tr, px = S["trend"].get(s), mid(s)
            if not tr or not px or plans.get_open(s):
                continue
            if btc["up200"] and tr["held"] < 1 and px > max(tr["trig"]):
                out.append(f"{c} 趨勢做多（現價 {plans.fmt(px)} 已站上 {plans.fmt(max(tr['trig']))}，等級看收盤成交量）")
            elif btc["up200"] and not tr.get("dip") and tr.get("floor", float("inf")) < px <= tr.get("dip_buy", 0):
                out.append(f"{c} 超跌買進（現價 {plans.fmt(px)} 已低於 {plans.fmt(tr['dip_buy'])}）")
    else:
        for s, x in (S.get("us_lv") or {}).items():
            px = mid(s)
            if x["ok"] and px and not plans.get_open(s) and x["floor"] < px <= x["buy"] and (sc := us_score(x, px)) >= 2:
                out.append(f"{x['name']} 超賣買進（現價 {plans.fmt(px)} 已低於 {plans.fmt(x['buy'])}，預估 {sc} 分）")
    return out


def pending_exits(session: str) -> list:
    """Open plans whose exit rule the coming close would trigger at the live price."""
    out = []
    kinds = ("trend", "cdip") if session == "utc" else ("rsi2",)
    for p in plans.load()["open"].values():
        if p["kind"] not in kinds or not p.get("exit"):
            continue
        px = mid(p["sym"])
        if not px:
            continue
        below = p["kind"] == "trend" and p["side"] > 0  # trend longs leave on weakness; dips (and shorts) leave on strength
        if (px < p["exit"]) if below else (px > p["exit"]):
            out.append(f"{p['name']}（{p['stats']['name']}）現價 {plans.fmt(px)} {'跌破' if below else '站上'} "
                       f"{plans.fmt(p['exit'])}，目前 {p['side'] * (px / p['entry'] - 1):+.1%}")
    return out


def rebalance_preview(ST: dict, tok_fn, now: datetime) -> dict | None:
    """Momentum picks if the month ended at the latest price (Yahoo's bar for today is live during the session)."""
    U = tok_fn()
    if not P._complete(U):
        return None
    sig = P.signal(U.dropna(how="all").ffill(limit=3))  # a ticker missing today's print keeps yesterday's close
    prov = set(sig["targets"])
    held = set()
    if ST["fund"]:
        held |= {t for t, s in fund.SPOT.items() if ST["fund"]["targets"].get(s, 0) > 0}
    if ST["paper"]:
        held |= {t for t, s in P.SYM.items() if s in ST["paper"]["pos"]}
    end = P.next_rebalance(now)
    days = max(int(np.busday_count(now.astimezone(P.ET).date(), end)) + 1, 0)
    add, drop = sorted(prov - held), sorted(held - prov)
    if held and (add or drop) and days <= 3:
        alert("action", "rebal", "月底換股預告",
              f"{f'距離月底結算還有 {days} 個交易日' if days else '本月已結束，下一輪執行就會換股'}。若以現價結算："
              f"賣出 {'、'.join(E.TOKENS[t] for t in drop) or '無'}，買進 {'、'.join(E.TOKENS[t] for t in add) or '無'}。",
              key=f"rebal:{end}:{'+'.join(add)}:{'+'.join(drop)}", cool=86400)
    tok = lambda xs: [E.TOKENS[t] for t in xs]
    return {"end": end.isoformat(), "days": days, "add": tok(add), "drop": tok(drop), "held": tok(sorted(held)),
            "rows": [{**r, "token": E.TOKENS[r["t"]]} for r in sig["rows"]][:8], "date": sig["date"]}


def accounts(ST: dict, q: dict) -> list:
    """Equity, drawdown and new fills of every paper account; alerts on fills and on each new 5% drawdown step."""
    accs = []
    st = ST["fund"]
    if st:
        accs.append(("fund", "多策略組合", st, fund.equity(st, q), lambda f: short(f["sym"])))
    st = ST["paper"]
    if st:
        accs.append(("paper", "趨勢動能前五", st, P.equity(st, q), lambda f: short(f["token"])))
    for b, c in E.BOTS.items():
        st = ST["bots"][b]
        if st and c["symbol"] in q:
            accs.append((f"bot-{b}", c["name"], st, bots.equity(st, q[c["symbol"]]["mid"]), lambda f, s=c["symbol"]: short(s)))
    out = []
    for aid, name, st, eq, sym_of in accs:
        peak = max([st["capital"]] + [m["eq"] for m in st["marks"]] + [eq])
        dd = eq / peak - 1
        last = st["fills"][-1]["t"] if st["fills"] else ""
        if aid in S["seen"] and last and last != S["seen"][aid]:
            seen = datetime.fromisoformat(S["seen"][aid]) if S["seen"][aid] else None
            new = [f for f in st["fills"] if not seen or datetime.fromisoformat(f["t"]) > seen]
            if new:
                legs = "、".join(f"{'買' if f['side'] == 'BUY' else '賣'} {sym_of(f)}" for f in new[:6]) + ("…" if len(new) > 6 else "")
                alert("action", "fill", f"{name} 成交 {len(new)} 筆", f"{legs}。原因：{new[-1]['why']}", key=f"fill:{aid}:{last}")
        S["seen"][aid] = last
        step = max([x for x in DD_STEPS if dd <= -x] or [0.0])
        if step > S["dd"].get(aid, 0.0) and aid in S["dd"]:
            alert("critical", "risk", f"{name} 回撤 {dd:.1%}",
                  f"淨值 {eq:,.0f}，比高點 {peak:,.0f} 低 {-dd:.1%}，跌破 -{step:.0%} 警戒線。", key=f"dd:{aid}:{step}:{peak:.0f}", cool=7 * 86400)
        S["dd"][aid] = step if dd < -0.02 else 0.0  # re-arms once the account is back within 2% of its high
        out.append({"id": aid, "name": name, "equity": eq, "total": eq / st["capital"] - 1, "dd": dd, "peak": peak,
                    "fills": len(st["fills"]), "pending": len(st["pending"])})
    return out


def weekly_review(now: datetime, fund_track=None):
    """Mondays after the UTC close: what the record taught us this week, in one message. fund_track may be a callable,
    so the paper-vs-model comparison is only computed when the review is actually sent."""
    t = now.astimezone(UTC)
    if t.weekday() != 0 or t.hour * 60 + t.minute < 15:
        return
    week = t.strftime("%G-W%V")
    if f"review:{week}" in S["fired"]:
        return
    if callable(fund_track):
        try:
            fund_track = fund_track()
        except Exception as e:
            log.warning("weekly review: fund tracking failed: %s", e)
            fund_track = None
    since = t - timedelta(days=7)
    with LOCK:
        recent_ = [a for a in ALERTS if datetime.fromisoformat(a["t"]) >= since]
    kinds = {}
    for a in recent_:
        kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
    parts = [f"上週共 {len(recent_)} 則警報（" + "、".join(f"{KIND_LABEL.get(k, k)} {n}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])) + "）" if recent_ else "上週沒有警報"]
    ids = {a["id"] for a in recent_}
    hr = [o["r"] for o in S["outcomes"].values() if o["id"] in ids and o["h"] == 3600]
    if hr:
        parts.append(f"1 小時後往警報方向走的比例 {sum(r > 0 for r in hr) / len(hr):.0%}（{len(hr)} 筆）")
    cal = [r for r in _calib_rows() if r.get("bar", "") >= since.strftime("%Y-%m-%d")]
    pts = [(p, r["flipped"]) for r in cal for _, tau, p in r["ps"] if tau <= 0.25]
    if pts:
        brier = sum((calibrated(p) - f) ** 2 for p, f in pts) / len(pts)
        parts.append(f"收盤翻轉機率的 Brier {brier:.3f}（歷史重播 {CALIB_HIST['brier']:.3f}，{len(cal)} 根 K 線）")
    done = [c for c in plans.load()["closed"] if datetime.fromisoformat(c["closed"]) >= since]
    if done:
        parts.append(f"交易計畫結束 {len(done)} 筆，勝率 {sum(c['ret'] > 0 for c in done) / len(done):.0%}、平均每筆 {sum(c['ret'] for c in done) / len(done):+.2%}"
                     f"（{'、'.join(sorted({c['stats']['name'] for c in done}))}）")
    sh = [c for c in plans.load().get("shadow_closed", []) if datetime.fromisoformat(c["closed"]) >= since]
    if sh:  # what the filters turned down did meanwhile: the evidence for (or against) each filter keeps growing
        avg = sum(c["ret"] for c in sh) / len(sh)
        parts.append(f"被濾網擋掉、只在背景追蹤的訊號結束 {len(sh)} 筆，平均每筆 {avg:+.2%}"
                     + (f"（正式計畫 {sum(c['ret'] for c in done) / len(done):+.2%}）" if done else ""))
    mk = (S.get("mkt_rec") or {}).get("rows") or {}
    if mk:  # the live rules on the market's last year: many more trades than the live record has
        parts.append("近一年市場回放（同一套規則）：\n" + "\n".join(f"・{r['name']} {r['n']} 筆 {r['avg']:+.1%}（研究 {r['exp_avg']:+.1%}）"
                                                                + ("，低於研究範圍" if r["weak"] else "") for r in mk.values()))
    off = downtime(since.timestamp(), t.timestamp())
    if off >= 300:
        parts.append(f"雷達離線共 {_off_text(off)}（{off / (7 * 86400):.1%} 的時間）")
    if fund_track and fund_track.get("cost_bp") is not None:
        parts.append(f"多策略組合實際交易成本 {fund_track['cost_bp']:.1f} bp（回測假設 {fund_track['model_cost_bp']:.0f} bp）")
        if fund_track.get("sessions", 0) >= 5:
            parts.append(f"模擬盤 {fund_track['paper']:+.2%} 對模型 {fund_track['model']:+.2%}（{fund_track['sessions']} 個交易日）")
    alert("info", "review", f"每週檢討 {week}", "\n".join(parts), key=f"review:{week}", cool=8 * 86400)


MM = 0.01  # maintenance margin assumed on perp notional (Pionex tiers are lower for majors; this errs on the safe side)


def fund_health(ST: dict, q: dict, tok_fn, cr_fn) -> dict | None:
    """Is the fund's thesis holding? Model returns of both sleeves on the latest closes: their 60-day correlation (the
    whole edge rests on it staying low), each sleeve's drawdown against its worst in the research, and how far a
    uniform move of everything would go before the perp book hits maintenance margin."""
    st = ST["fund"]
    if not st:
        return None
    U, K = tok_fn(), cr_fn()
    if not (fund._complete_us(U) and fund._complete_cr(K)):
        return None
    D = E.fund_backtest(U, fund._crypto_frame(K)).iloc[-252:]
    dd = {k: float(((1 + D[k]).cumprod() / (1 + D[k]).cumprod().cummax() - 1).iloc[-1]) for k in ("us", "crypto", "fund")}
    worst = {"us": E.FUND_RESEARCH["sleeves"][0]["mdd"], "crypto": E.FUND_RESEARCH["sleeves"][2]["mdd"], "fund": E.FUND_RESEARCH["leverage"][1]["mdd"]}  # the 15 tradable coins
    eq = fund.equity(st, q)
    legs = [(s_, p["qty"] * fund._mid(q, s_, p)) for s_, p in list(st["spot"].items()) + list(st["perp"].items())]
    net = sum(v for _, v in legs)
    gross_perp = sum(abs(v) for s_, v in legs if s_.endswith("_PERP"))
    liq = None if abs(net) < 1e-9 else -(eq - MM * gross_perp) / net  # uniform move that eats equity down to margin
    return {"corr60": float(D.us.tail(60).corr(D.crypto.tail(60))), "corr_hist": E.FUND_RESEARCH["corr"], "dd": dd, "worst": worst,
            "r60": {k: float((1 + D[k].tail(60)).prod() - 1) for k in ("us", "crypto", "fund")}, "liq_move": liq, "net": net / eq if eq else None}


STARTED = time.time()


def input_checks(now: datetime, earn_fn=None) -> list:
    """Inputs the plan signals need, missing long enough that a strategy has silently stopped. Quiet for the first
    ten minutes after a start, while candles and dates are still loading."""
    if now.timestamp() - STARTED < 600:
        return []
    out, utc = [], now.astimezone(UTC)
    day = utc.strftime("%Y-%m-%d")
    n = sum(1 for c in PLAN_COINS if S["trend"].get(f"{c}_USDT_PERP", {}).get("day") == day)
    if utc.hour >= 2 and n < len(PLAN_COINS) // 2:
        out.append(f"加密日線今天只更新了 {n}/{len(PLAN_COINS)} 檔，趨勢與超跌訊號可能停擺")
    t, last = now.astimezone(P.ET), S.get("us_lv_day")
    if last and t.hour * 60 + t.minute >= 17 * 60 + 30:  # a lone holiday never counts: two missing sessions do
        missed = len(pd.bdate_range(pd.Timestamp(last) + pd.Timedelta(days=1), pd.Timestamp(t.date())))
        if missed >= 2:
            out.append(f"美股日線停在 {last}（少了 {missed} 個交易日），超賣反彈訊號暫停")
    if earn_fn:
        e = earn_fn() or {}
        got = sum(1 for v in e.values() if v)
        if e and got < len(e) / 2:
            out.append(f"財報日期只抓到 {got}/{len(e)} 檔，財報跳空訊號可能漏掉")
    return out


def health_alerts(h: dict | None):
    if not h:
        return
    if h["corr60"] >= 0.5:
        alert("watch", "health", "美股與加密趨勢同漲同跌", f"近 60 天兩邊的相關係數 {h['corr60']:+.2f}（研究期間平均 {h['corr_hist']:+.2f}），分散效果變弱，組合波動會比平常大。",
              key="health:corr", cool=7 * 86400)
    for k, label in (("us", "美股動能"), ("crypto", "加密趨勢"), ("fund", "多策略組合模型")):
        if h["dd"][k] <= 0.8 * h["worst"][k]:
            alert("watch", "health", f"{label}回撤接近歷史紀錄", f"模型目前距高點 {h['dd'][k]:.1%}，研究期間最深 {h['worst'][k]:.1%}。這是策略可能進入不利環境的訊號，值得檢查。",
                  key=f"health:dd:{k}", cool=7 * 86400)


def focus(snap: dict, now: datetime) -> list:
    """The few things worth reading first, most important first: [{"lv", "icon", "text", "sym"?}]."""
    out = []
    for p in (snap.get("plans") or {}).get("open", []):
        age = (now - datetime.fromisoformat(p["t"])).total_seconds() / 3600
        if age <= 24:
            word = "做多" if p["side"] > 0 else "做空"
            how = plans.rule(p)
            out.append({"lv": "action", "icon": "ph-target", "sym": p["sym"], "k": 0.9 if p["grade"] == "A" else 0.65,
                        "text": f"{word} {p['name']}（{p['stats']['name']} {p['grade']} 級）：進場 {plans.fmt(p['entry'])}，{how}，倉位約本金 {p['pct']:.0%}"})
    for r in snap.get("triggers") or []:
        pending = abs(r["live"] - r["held"]) > 1e-9
        if pending or r["p"] >= 0.3:
            mins = (datetime.fromisoformat(r["closes"]) - now).total_seconds() / 60
            when = f"{mins / 60:.0f} 小時後收盤" if mins >= 90 else f"{mins:.0f} 分鐘後收盤"
            text = (f"{r['name']}（{r['acct']}）現價收盤會從{r['held_txt']}變成{r['live_txt']}，收盤時仍維持的機率 {r['p']:.0%}，{when}" if pending
                    else f"{r['name']}（{r['acct']}）離觸發價很近，{when}翻轉的機率 {r['p']:.0%}")
            out.append({"lv": "action" if r["p"] >= FLIP_PUSH else "watch", "icon": "ph-shuffle", "text": text, "sym": r["sym"], "k": r["p"]})
    for a in snap.get("accounts") or []:
        if a["dd"] <= -0.05:
            out.append({"lv": "critical" if a["dd"] <= -0.15 else "watch", "icon": "ph-trend-down",
                        "text": f"{a['name']} 距高點 {a['dd']:.1%}（淨值 {a['equity']:,.0f}）", "k": -a["dd"]})
    rb = snap.get("rebal")
    if rb and rb["days"] <= 3 and (rb["add"] or rb["drop"]):
        out.append({"lv": "action", "icon": "ph-calendar-check", "k": 0.7,
                    "text": f"月底換股預告：{rb['days']} 個交易日後若以現價結算，賣出 {'、'.join(rb['drop']) or '無'}、買進 {'、'.join(rb['add']) or '無'}"})
    m = snap.get("market") or {}
    for r in m.get("movers") or []:
        if r["name"] in ("BTC", "ETH") and r["z15"] is not None and abs(r["z15"]) >= 3:
            out.append({"lv": "watch", "icon": "ph-lightning", "sym": r["sym"], "k": 0.5,
                        "text": f"{r['name']} 15 分鐘 {r['m15']:+.1%}，約平常波動的 {abs(r['z15']):.0f} 倍"})
    if not snap.get("us_open"):
        for s_, name in (("SPYX_USDT_PERP", "SPY"), ("QQQX_USDT_PERP", "QQQ")):
            b, ref = stream.quote(s_), S["ref"].get(s_)
            if b and ref and abs(b["mid"] / ref[0] - 1) >= 0.01:
                g = b["mid"] / ref[0] - 1
                out.append({"lv": "watch", "icon": "ph-moon-stars", "sym": s_, "k": 0.4,
                            "text": f"美股休市中，{name} 的 24 小時報價比 {ref[1]} {'高' if g > 0 else '低'} {abs(g):.1%}，下次開盤可能跳空"})
    h = snap.get("health")
    if h and h["corr60"] >= 0.5:
        out.append({"lv": "watch", "icon": "ph-link", "k": 0.6, "text": f"美股與加密趨勢近 60 天的相關係數升到 {h['corr60']:+.2f}，分散效果變弱"})
    if h and h.get("liq_move") is not None and abs(h["liq_move"]) < 0.5:
        out.append({"lv": "critical", "icon": "ph-warning-octagon", "k": 1.0,
                    "text": f"所有資產同時{'下跌' if h['liq_move'] < 0 else '上漲'} {abs(h['liq_move']):.0%} 就會碰到合約維持保證金"})
    order = {"critical": 0, "action": 1, "watch": 2, "info": 3}
    out.sort(key=lambda x: (order[x["lv"]], -x.get("k", 0)))
    return [{k: v for k, v in x.items() if k != "k"} for x in out[:6]]


def held_symbols(ST: dict) -> dict:
    """symbol -> {"who": account names holding it, "qty": summed perp quantity (signed)}."""
    out = {}
    def add(s, who, qty=0.0):
        h = out.setdefault(s, {"who": [], "qty": 0.0})
        h["who"].append(who)
        h["qty"] += qty
    st = ST["fund"]
    if st:
        for s in st["spot"]:
            add(s, "多策略組合")
        for s, p in st["perp"].items():
            add(s, "多策略組合", p["qty"])
    for s in ST["paper"]["pos"] if ST["paper"] else ():
        add(s, "趨勢動能前五")
    for b, c in E.BOTS.items():
        st = ST["bots"][b]
        if st and st["qty"]:
            add(c["symbol"], c["name"], st["qty"])
    return out


def market(q: dict, now: float, held: dict) -> dict:
    """Movers, funding extremes and market pulse over liquid markets; shock alerts for held legs and the whole market."""
    st = S["stats"]
    liq = [s for s, x in st.items() if s in q and (s in held or x["amount"] >= (LIQ_PERP if s.endswith("_PERP") else LIQ_SPOT))
           and not s.startswith(("USDC", "FDUSD", "DAI", "TUSD", "USDE"))]
    rows = []
    for s in liq:
        r15, z15 = move(s, q, now, 15)
        r60, _ = move(s, q, now, 60)
        rows.append({"sym": s, "name": short(s), "perp": s.endswith("_PERP"), "px": q[s]["mid"], "m15": r15, "z15": z15,
                     "h1": r60, "d1": st[s]["chg"], "amount": st[s]["amount"], "held": held.get(s, {}).get("who", [])})
    warm = any(r["z15"] is not None for r in rows)
    perps = [r for r in rows if r["perp"]]
    h1 = [r["h1"] for r in perps if r["h1"] is not None]
    if len(h1) >= 20:
        med = float(np.median(h1))
        if abs(med) >= 0.03:
            alert("critical" if med < 0 else "action", "market", f"全市場{'急跌' if med < 0 else '急漲'}",
                  f"過去 60 分鐘，{len(h1)} 檔主要合約的中位數 {med:+.1%}。檢查部位與保證金。", key=f"market:{med > 0}",
                  sym="BTC_USDT_PERP", side=1 if med > 0 else -1, px=q.get("BTC_USDT_PERP", {}).get("mid"))
    key = (lambda r: -abs(r["z15"])) if warm else (lambda r: -abs(r["d1"]))
    fl = []
    for r in perps:
        a = ann_funding(r["sym"])
        if a is not None:
            fl.append({"sym": r["sym"], "name": r["name"], "ann": a, "rate": S["funding"][r["sym"]]["rate"], "held": r["held"],
                       "ivl": S["ivl"].get(r["sym"])})
    fl.sort(key=lambda x: -x["ann"])
    want = sorted((r["sym"] for r in perps), key=lambda s: -abs(S["funding"].get(s, {}).get("rate", 0)))
    _learn_intervals([s for s in held if s.endswith("_PERP")] + want)
    for s, h in held.items():  # funding running against a held perp leg
        a = ann_funding(s)
        if a is not None and h["qty"] and a * np.sign(h["qty"]) >= 0.30:
            alert("watch", "funding", f"{short(s)} 資金費率對持倉不利",
                  f"年化 {a:+.0%}，部位在{'多' if h['qty'] > 0 else '空'}方，每期都在付費（{'、'.join(h['who'])}）。",
                  key=f"funding:{s}", push=False, cool=8 * 3600)
    btc = next((r for r in perps if r["sym"] == "BTC_USDT_PERP"), None)
    eth = next((r for r in perps if r["sym"] == "ETH_USDT_PERP"), None)
    known = [x["ann"] for x in fl]
    return {"warm": warm, "n_liquid": len(liq), "movers": sorted(rows, key=key)[:14],
            "funding": {"hi": [x for x in fl if x["ann"] > 0][:6], "lo": [x for x in fl[::-1] if x["ann"] < 0][:6], "known": len(fl)},
            "pulse": {"btc": btc, "eth": eth, "breadth": float(np.mean([r["d1"] > 0 for r in perps])) if perps else None,
                      "median_d1": float(np.median([r["d1"] for r in perps])) if perps else None,
                      "median_funding": float(np.median(known)) if len(known) >= 10 else None,
                      "hot": sum(1 for r in rows if r["z15"] is not None and abs(r["z15"]) >= 3)}}


def _last_session(now: datetime):
    """The US session whose close a gap should be measured from: today's once it is over, else the previous weekday."""
    t = now.astimezone(P.ET)
    d = t.date()
    if t.weekday() < 5 and t.hour * 60 + t.minute >= 960 and d.isoformat() not in US_HOLIDAYS:
        return d
    d -= timedelta(days=1)
    while d.weekday() >= 5 or d.isoformat() in US_HOLIDAYS:
        d -= timedelta(days=1)
    return d


def gaps(q: dict, tok_fn, bot_fn, now: datetime, held: dict) -> list:
    """Stock tokens against the last official close: the overnight/weekend move the market will open into."""
    rows = []
    U = tok_fn()
    pairs = [(t, f"{x}_USDT", U[t].dropna() if t in U else None) for t, x in E.TOKENS.items() if t != "GLD"]  # PAXG is 1 oz, not GLD
    pairs += [(b["data"], b["symbol"], bot_fn(b["data"])) for b in E.BOTS.values() if b["session"] == "us"]
    closed, last = not us_open(now), _last_session(now)
    for t, s, c in pairs:
        if c is None or not len(c) or s not in q:
            continue
        done = bots.completed(c.dropna(), "us", now)
        base, day = float(done.iloc[-1]), done.index[-1].strftime("%Y-%m-%d")
        perp = None if s.endswith("_PERP") else stream.quote(s + "_PERP")  # thin weekend spot books: the perp prices the open better
        g = (perp or q[s])["mid"] / base - 1
        who = held.get(s, {}).get("who", [])
        rows.append({"t": t, "sym": s, "name": short(s), "close": base, "day": day, "mid": (perp or q[s])["mid"], "gap": g, "held": who})
        # only against the latest session's close: right after 16:00, or when Yahoo's newest bar came back empty, the
        # reference is an older close and the session's own move would read as an off-hours gap
        if closed and who and abs(g) >= 0.03 and done.index[-1].date() >= last:
            alert("action", "gap", f"{short(s)} 盤外{'大漲' if g > 0 else '大跌'} {g:+.1%}",
                  f"美股休市中，代幣報價比 {day} 收盤 {base:,.2f} {'高' if g > 0 else '低'} {abs(g):.1%}，開盤可能跳空。持有於：{'、'.join(who)}。",
                  key=f"gap:{s}:{day}:{g > 0}", cool=86400, sym=s + "_PERP" if perp else s, side=1 if g > 0 else -1, px=(perp or q[s])["mid"])
    rows.sort(key=lambda r: -abs(r["gap"]))
    return rows


def _perp_daily(sym: str, day: str) -> pd.DataFrame:
    """Completed UTC daily candles of a Pionex perp (the bar opening today is still forming and is dropped)."""
    ks = P._get(f"/market/klines?symbol={sym}&interval=1D&limit=300")["klines"]
    d = pd.DataFrame({k: [float(x[k.lower()]) for x in ks] for k in ("Open", "High", "Low", "Close", "Volume")},
                     index=[pd.Timestamp(x["time"], unit="ms") for x in ks]).sort_index()
    return d[d.index < pd.Timestamp(day)]


# Coins the crypto plans cover: the streamed 20 plus established coins with 500+ days on Pionex (not on the live board).
# Research: a broader set of coins did as well per trade and better per account (more signals, same rules).
PLAN_EXTRA = ["AAVE", "CRV", "HBAR", "XLM", "ETC", "FIL", "ATOM", "INJ", "TAO", "PEPE", "ONDO", "WLD", "APT", "ARB", "OP", "ENA", "SHIB", "ALGO",
              "RENDER", "FET"]
PLAN_COINS = list(dict.fromkeys(stream.CRYPTO + PLAN_EXTRA))  # BTC first: its regime gates the others


def mid(s: str) -> float | None:
    """Freshest price of any Pionex market: the stream, else the 20-second REST scan."""
    b = stream.quote(s) or S["q"].get(s)
    return b["mid"] if b else None


def trend_states(now: datetime, budget: int = 10):
    """The fund's 20/50/100-day vote for every streamed crypto perp, from its own Pionex daily candles: the vote at the
    last close, the three closes that would flip it today, and daily vol. Refreshed once per UTC day, a few per scan."""
    day = now.astimezone(UTC).strftime("%Y-%m-%d")
    for c in PLAN_COINS:
        s = f"{c}_USDT_PERP"
        if S["trend"].get(s, {}).get("day") == day:
            continue
        if budget <= 0:
            return
        budget -= 1
        f = _perp_daily(s, day)
        d = f.Close
        if len(d) >= 110:
            v = E.crypto_vote(d)
            S["trend"][s] = {"day": day, "held": float(v.iloc[-1]), "prev": float(v.iloc[-2]), "sigma": float(np.log(d).diff().iloc[-30:].std()),
                             "trig": sorted(float(d.iloc[-(n - 1):].mean()) for n in (20, 50, 100)), "atr": plans.atr(f),
                             "close": float(d.iloc[-1]), "r30": float(d.iloc[-1] / d.iloc[-31] - 1), "dd90": float(d.iloc[-1] / d.iloc[-90:].max() - 1),
                             "vr": float(f.Volume.iloc[-1] / f.Volume.iloc[-21:-1].mean()) if f.Volume.iloc[-21:-1].mean() > 0 else 0.0,
                             "ma5": float(d.iloc[-5:].mean()), "ma5_be": float(d.iloc[-4:].mean()),
                             **dict(zip(("dip_prev", "dip"), ((d > d.rolling(200).mean()) & (plans.rsi(d, 2) < 5)).iloc[-2:].tolist())),
                             "dip_buy": plans.rsi2_trigger(d), "floor": float(d.iloc[-199:].mean()),
                             "above200": float(d.iloc[-1] / d.iloc[-200:].mean() - 1) if len(d) >= 200 else 0.0, "r2": float(plans.rsi(d, 2).iloc[-1]),
                             **({"up200": bool(d.iloc[-1] > d.iloc[-200:].mean())} if len(d) >= 200 else {})}


def board_trend(s: str, px: float, now: datetime) -> dict:
    """Live vote, distance to the nearest flip level and the calibrated odds the vote changes at today's close."""
    tr = S["trend"].get(s)
    if not tr:
        return {}
    live = sum(np.sign(px - x) for x in tr["trig"]) / 3
    lo, hi = max([x for x in tr["trig"] if x < px], default=None), min([x for x in tr["trig"] if x > px], default=None)
    tau = tau_days("utc", now)
    if live > tr["held"] + 1e-9:
        p = close_odds(px, lo, None, tr["sigma"], tau)
    elif live < tr["held"] - 1e-9:
        p = close_odds(px, None, hi, tr["sigma"], tau)
    else:
        p = 1 - close_odds(px, lo, hi, tr["sigma"], tau)
    near = min(tr["trig"], key=lambda x: abs(x / px - 1))
    return {"v": live, "vh": tr["held"], "nd": near / px - 1, "pf": calibrated(p)}


# hours after a US close in which a new dip plan is still taken (at the live perp price, resized). Research r39 (112
# graded dips on the Pionex perps' hourly candles): bought up to 9 hours after the close they made as much as at the close
# (+3.0% vs +2.9% a trade, both halves); from 12 hours on less (+2.7%, by the next open +2.1%).
FRESH_H = 9
# Crypto plans found late (the server or the laptop was asleep at 00:00 UTC) enter at the live price, same stop and exit
# (resized from that price). How late is still worth it (research r35, hourly candles, two sets of 20 coins): trend
# entries lose about 0.05% an hour (1.2% over 23 hours in both sets, as r9), dips nothing measurable. Trend A (+6.9% a
# trade since 2022) and the dips stay well positive up to the next close; trend B (+0.5%) is break-even by ~8 hours.
CRYPTO_FRESH_H = {"trendA": 23, "trendB": 8, "cdip": 23}


def _closed_alert(r: dict, word: str, reason: str, key: str):
    """Tell the user a plan ended, as the closing order (shadow plans end silently). A buy limit that never filled is
    cancelled instead."""
    if not r or r.get("shadow"):
        return
    if r.get("cancelled"):
        alert("watch", "plan", f"取消掛單 {r['name']}｜還沒成交就先反彈", plans.cancel_text(r, f"還沒成交就先反彈（{reason}），這次不追。"), key=key, sym=r["sym"])
    else:
        alert("watch", "plan", plans.close_title(r, word), plans.close_text(r, reason), key=key, sym=r["sym"])


def _start(p: dict, live: bool, reason: str, key: str, title: str, level: str = "watch", cool: float = 3 * 86400):
    """Open a plan in the live book with a notification, or follow it silently in the shadow book. The learning rules
    decide first (plans.route): a paused kind goes to the shadow book, a kind at half risk opens at half, a promoted
    filter's signal opens live at half risk. A signal already notified today (the key fired) is left alone: a restart
    re-runs the day's pass."""
    if key in S["fired"]:
        return
    p["day"] = key.rsplit(":", 1)[-1]
    p["fund_ann"] = ann_funding(p["sym"])
    p, reason = plans.route(p, None if live else reason)
    live = reason is None
    if live and (not p.get("notional") or p.get("qty") == 0):  # the budget is full (or what is left rounds to 0 units on Pionex):
        live, reason = False, p.pop("promoted", None) or "full"  # nothing to place, so no push; the shadow book follows it
    if live:
        if plans.open_plan(p):
            alert(level, "plan", plans.title(p), plans.text(p), key=key, cool=cool, sym=p["sym"], side=p["side"], px=p["entry"], plan=p)
        elif p.get("promoted"):  # the market already holds a plan: the filter's own record still follows the signal
            plans.open_plan({k: v for k, v in p.items() if k != "promoted"}, shadow=p["promoted"])
    else:
        plans.open_plan(p, shadow=reason)


def _late(p: dict, px: float, since: timedelta) -> dict:
    """A crypto plan found well after its close: enter at the live price, keep the stop and exit levels. A B dip's buy
    limit keeps waiting while the price is above it (bought now once it is under); the dips' insurance stop stays
    INS_ATR under the actual entry. plan_px keeps the price the plan was written at, for the daily review."""
    p = {**p, "late": round(since.total_seconds() / 3600, 1), "plan_px": p.get("signal_px") or p["entry"]}
    if p.get("pending"):
        if px > p["limit"]:
            return p
        p = {k: v for k, v in p.items() if k not in ("pending", "limit", "limit_until", "signal_px")}
    if p.get("ins_stop"):
        p["ins_stop"] = px - plans.INS_ATR * p["atr"]
    p["entry"] = px
    return p


def trend_signals(now: datetime):
    """Once per coin per UTC day, after its new candle is in. Trend: a plan when the vote turns fully long (BTC above
    its 200-day, grade A/B) or fully short (BTC below it, coin weaker than BTC), ended by the first close that loses an
    average. Dips: RSI(2) under 5 above the 200-day with BTC above its own, ended by a close above the 5-day. Signals
    the filters turn down, or found too late to act on, are followed in the shadow book."""
    day = now.astimezone(UTC).strftime("%Y-%m-%d")
    btc = S["trend"].get("BTC_USDT_PERP")
    if not btc or btc["day"] != day or "up200" not in btc:
        return  # the regime decides which side may trade: wait for BTC's candle
    since = now.astimezone(UTC) - datetime.fromisoformat(day).replace(tzinfo=UTC)
    late = since > timedelta(hours=1)
    fresh = lambda k: since < timedelta(hours=CRYPTO_FRESH_H.get(k, CRYPTO_FRESH_H["trendB"]))  # noqa: E731
    todo = []  # new plans of this pass; the best take the risk budget first (account research: trend A, then the best dips)
    for c in PLAN_COINS:
        s = f"{c}_USDT_PERP"
        tr = S["trend"].get(s)
        if not tr or tr["day"] != day or tr.get("planned"):
            continue
        tr["planned"] = True
        held, px = tr["held"], tr["close"]
        for shadow in (False, True):  # the day's exits and moving exit levels, in both books
            op = plans.get_open(s, shadow)
            if op and op["kind"] == "cdip":
                if px > tr["ma5"]:
                    _closed_alert(plans.close_plan(s, px, "signal", now.timestamp(), shadow=shadow), "收盤站上 5 日線",
                                  f"日線收盤 {plans.fmt(px)} 站上 5 日線 {plans.fmt(op['exit'])}", f"plan-exit:{s}:{day}")
                else:
                    plans.update(s, shadow, exit=tr["ma5_be"])
            elif op and op["kind"] == "trend":
                if (held < 1) if op["side"] > 0 else (held > -1):
                    _closed_alert(plans.close_plan(s, px, "signal", now.timestamp(), shadow=shadow), f"收盤{'跌破' if op['side'] > 0 else '站上'}均線",
                                  f"日線收盤 {plans.fmt(px)} {'跌破' if op['side'] > 0 else '站上'} {plans.fmt(op['exit'])}（趨勢結束）", f"plan-exit:{s}:{day}")
                else:
                    plans.update(s, shadow, exit=max(tr["trig"]) if op["side"] > 0 else min(tr["trig"]))
        key, free = f"plan:{s}:{day}", not plans.get_open(s)
        if tr.get("dip") and not tr.get("dip_prev"):
            score = plans.dip_score(tr.get("vr", 1.0), tr.get("above200", 0.0), btc.get("r2", 50.0))
            t0 = datetime.fromisoformat(day).replace(tzinfo=UTC)
            p = plans.cdip_plan(s, c, px, tr["atr"], tr["ma5_be"], t0 + timedelta(days=10), score=score, limit_until=t0 + timedelta(hours=plans.LIMIT_HOURS))
            if late and (lv := mid(s)):
                p = _late(p, lv, since)
            ok = btc["up200"] and fresh("cdip") and free and score >= 1 and p["entry"] < p["exit"]  # late: not once the bounce is done
            reason = "btcdown" if not btc["up200"] else "dipweak" if score < 1 else "stale" if not ok and free else "busy"
            todo.append((1 if score >= 3 else 2 if score == 2 else 4, p, ok, reason, key, f"買進機會：{c}（{p['stats']['name']} {p['grade']} 級）", "watch"))
            continue
        side = 1 if held == 1 and tr["prev"] != 1 else -1 if held == -1 and tr["prev"] != -1 else 0
        if not side:
            continue
        regime = (side > 0) == btc["up200"]
        grade = plans.trend_grade(side, tr["vr"], tr["dd90"], tr["r30"] - btc["r30"])
        # shorts drag a combined account down (research r8): followed in the shadow book only
        reason = ("regime" if not regime else "short" if side < 0 else "nograde" if not grade
                  else "btcweak" if grade == "B" and c != "BTC" and btc["held"] < 0  # B-grade alts lost money while BTC itself leaned short (r16)
                  else "stale" if not fresh(f"trend{grade}") else "busy" if not free else "")
        p = plans.trend_plan(s, c, grade or ("B" if side > 0 else "C"), px, tr["atr"], max(tr["trig"]) if side > 0 else min(tr["trig"]))
        if late and (lv := mid(s)):
            p = _late(p, lv, since)
            if not reason and side * (p["entry"] - p["stop"]) <= 0:
                reason = "stale"  # already through the stop
        if reason == "short" and grade and fresh(f"trend{grade}") and f"short:{s}:{day}" not in S["fired"]:  # visible for reference, never pushed
            alert("info", "plan", f"做空觀察：{c}（趨勢轉空・只追蹤，不建議下單）",
                  "研究顯示做空在整體帳戶裡會拉低表現（加入後夏普從約 2.1 掉到 1.6），所以系統不推薦、只在背景照規則追蹤；"
                  "BTC 在 200 日線下時，空手通常是最好的部位。以下價位僅供參考：\n" + plans.text({**p, "watch_only": True}),
                  key=f"short:{s}:{day}", push=False, cool=3 * 86400, sym=s, plan={**p, "watch_only": True})
        todo.append((0 if grade == "A" else 3, p, not reason, reason, key, f"{'做多' if side > 0 else '做空'}訊號：{c}（{p['stats']['name']} {p['grade']} 級）",
                     "action" if grade == "A" else "watch"))
    for _, p, live, reason, key, title, level in sorted(todo, key=lambda x: x[0]):
        if live:  # size again now that better plans of the same pass may have used part of the budget
            p = plans.resize(p)
        _start(p, live, reason, key, title, level)


def us_tickers(F: dict) -> list:
    """(ticker, Pionex perp) for every stock in the frames whose Yahoo price agrees with its perp (a few Pionex names are
    not US listings, or map to a different company): within 20% of the perp's mid, checked once a day."""
    day = time.strftime("%Y-%m-%d")
    ok = S.setdefault("us_valid", {})
    if ok.get("_day") != day:
        ok.clear()
        ok["_day"] = day
    out = []
    for tk, f in F.items():
        s = f"{tk}X_USDT_PERP"
        if tk not in ok:
            q = stream.quote(s) or S["q"].get(s)
            c = f.c.dropna() if f is not None else None
            if not q or c is None or not len(c):
                continue  # no quote yet: try again next pass
            ok[tk] = abs(q["mid"] / float(c.iloc[-1]) - 1) < 0.20
        if ok[tk]:
            out.append((tk, s))
    return out


def us_signals(us_fn, now: datetime):
    """Once per US session, after the close: RSI(2) dips under 5 above the 200-day on the stock perps (SPY above its
    own 200-day), and their exits. The old RSI(2) < 10 rule and SPY-down dips are followed in the shadow book."""
    t = now.astimezone(P.ET)
    sess = _last_session(now)  # the latest session whose close has passed: still the right one after midnight
    day, end = sess.isoformat(), pd.Timestamp(sess) + pd.Timedelta(days=1)
    since = t - datetime(sess.year, sess.month, sess.day, 16, 0, tzinfo=P.ET)
    if since < timedelta(minutes=10) or S.get("us_day") == day:
        return
    fresh = since < timedelta(hours=FRESH_H)
    F = us_fn() or {}
    spy = F.get("SPY")
    spy = spy.c[spy.index < end].dropna() if spy is not None else None
    # the market regime decides every new dip: without SPY's close (a Yahoo gap) exits still run but new dips wait for
    # the next scan, instead of all being filed as "spydown"
    spy_ok = spy is not None and len(spy) >= 200 and spy.index[-1].strftime("%Y-%m-%d") == day
    spy_up = spy_ok and spy.iloc[-1] > spy.iloc[-200:].mean()
    spy_r2 = float(plans.rsi(spy, 2).iloc[-1]) if spy_ok else 50.0
    done, names, todo = 0, us_tickers(F), []
    for tk, s in names:
        f = F[tk]
        f = f[f.index < end]
        c = f.c.dropna()
        if len(c) < 210 or c.index[-1].strftime("%Y-%m-%d") != day:
            continue  # the session's close is not in yet
        done += 1
        px = float(c.iloc[-1])
        hi = f.h.loc[c.index]  # out at the first close above the prior session's high (research r20e)
        for shadow in (False, True):
            op = plans.get_open(s, shadow)
            if op and op["kind"] == "rsi2":
                if px > float(hi.iloc[-2]):
                    _closed_alert(plans.close_plan(s, px, "signal", now.timestamp(), shadow=shadow), "收盤高於前一天最高價",
                                  f"收盤 {plans.fmt(px)} 高於前一天最高價 {plans.fmt(float(hi.iloc[-2]))}", f"plan-exit:{s}:{day}")
                else:
                    plans.update(s, shadow, exit=float(hi.iloc[-1]))
        if not spy_ok:
            continue
        above, r2 = c > c.rolling(200).mean(), plans.rsi(c, 2)
        new = lambda th: bool((above & (r2 < th)).iloc[-1] and not (above & (r2 < th)).iloc[-2])
        n5, n10 = new(5), new(10)
        if not (n5 or n10):
            continue
        hlc = pd.DataFrame({"High": f.h, "Low": f.l, "Close": f.c}).loc[c.index]
        a, a_prev = plans.atr(hlc), plans.atr(hlc.iloc[:-1])
        news = bool((c.iloc[-1] - c.iloc[-2]) < -2.5 * a_prev)
        score = plans.rsi2_score(spy_r2, px / float(c.iloc[-200:].mean()) - 1, (px / float(c.iloc[-6]) - 1) / (a / px))
        until = us_session_end(sess, 20)
        p = plans.rsi2_plan(s, tk, px, a, float(hi.iloc[-1]), news=news, score=score, until=until)
        if news:  # what was filed or reported between the two closes; a label for the reader, the rule does not use it
            close = lambda d: datetime(d.year, d.month, d.day, 16, 0, tzinfo=P.ET)  # noqa: E731
            p["news_why"] = events.reason(tk, close(c.index[-2]), close(c.index[-1]))
        if since > timedelta(hours=1) and (q := stream.quote(s) or S["q"].get(s)):
            p = _late(p, q["mid"], since)  # found late (the computer was asleep): the perp's live price, insurance stop with it
        if not n5:  # the old RSI(2) < 10 rule only: follow it in the shadow book (live only if the rules promoted it)
            _start(p, False, "soft", f"plan:{s}:{day}", "")
            continue
        reason = ("spydown" if not spy_up else "news" if news else "rsiweak" if score < 2 else "stale" if not fresh
                  else "busy" if plans.get_open(s) else "")
        todo.append((-score, p, not reason, reason, f"plan:{s}:{day}", f"買進機會：{tk}（{p['stats']['name']} {p['grade']} 級）"))
    for _, p, live, reason, key, title in sorted(todo, key=lambda x: x[0]):  # 3 points before 2: the budget fits one or two
        _start(plans.resize(p) if live else p, live, reason, key, title)
    if names and done >= len(names) // 2 and spy_ok:
        S["us_day"] = day  # most closes (and SPY's) are in: this session is done


LEARN_TITLE = {"pause": "暫停訊號", "restore": "恢復訊號", "promote": "放行濾網", "demote": "重新擋下"}


def plan_alarms(rec: dict, now: datetime, shadow: dict | None = None, events: list | None = None):
    """A signal whose live average has fallen below what bad luck explains (the learning rules' half state), or a filter
    whose rejected signals beat the signal it protects: once a week each. Every pause, restore, promotion or demotion of
    the learning rules (plans.record()["learn"]["events"]): once, within a week of happening."""
    week = now.astimezone(UTC).strftime("%G-W%V")
    for e in events or []:
        if e["rule"] in LEARN_TITLE and now - datetime.fromisoformat(e["t"]) <= timedelta(days=7):
            nm = rec[e["name"]]["name"] if e["scope"] == "kind" and e["name"] in rec else plans.SHADOW.get(e["name"], e["name"])
            alert("watch", "plan", f"{LEARN_TITLE[e['rule']]}：{nm}", f"{e['why']}（學習規則第 {e['version']} 版，細節在復盤頁）",
                  key=f"learn:{e['scope']}:{e['name']}:{e['rule']}:{e['t']}", cool=60 * 86400)
    for k, r in (shadow or {}).items():
        if r.get("flag"):
            alert("watch", "plan", f"濾網檢討：{r['name']}",
                  f"被這個濾網擋掉、只在背景追蹤的訊號已有 {r['n']} 筆，平均 {r['avg']:+.2%}、勝率 {r['win']:.0%}，明顯比它保護的"
                  f"「{r['versus']}」研究預期（{r['exp_avg']:+.2%}）還好，超出運氣能解釋的範圍。這個濾網在現在的市場可能擋錯了；"
                  "證據再多一些（至少 30 筆、6 個月、校正多重檢定後仍顯著，而且對帳戶有幫助）時，系統會依規則自動半倉放行。",
                  key=f"filter:{k}:{week}", cool=7 * 86400)
    for k, r in rec.items():
        if r.get("state") == "half":
            alert("watch", "plan", f"訊號表現警報：{r['name']}",
                  f"實戰 {r['n']} 筆平均 {r['avg']:+.2%}、勝率 {r['win']:.0%}，研究是平均 {r['exp_avg']:+.2%}、勝率 {r['exp_win']:.0%}。"
                  "差距已超過正常運氣能解釋的範圍（95%），這個訊號在現在的市場可能變弱了；新訊號仍會通知，但建議倉位會自動減半，直到實戰表現回到正常範圍。",
                  key=f"alarm:{k}:{week}", cool=7 * 86400)


def late_limit(p: dict) -> float | None:
    """Hours after its signal that a plan is still worth entering (research r35, r39): the windows the radar itself uses."""
    k = plans.key(p)
    return CRYPTO_FRESH_H.get(k) or (CRYPTO_FRESH_H["cdip"] if p["kind"] == "cdip" else FRESH_H if p["kind"] == "rsi2" else None)


def still(p: dict, px: float | None, now: float | None = None) -> str:
    """A plan sent hours ago against the live price: can it still be entered as written? Also too late by the research
    (a trend B entry 8 hours after its close is about break-even), not only past its stop or exit."""
    if p.get("pending"):
        return f"限價 {plans.fmt(p['limit'])} 掛單中" + (f"，現價 {plans.fmt(px)}" if px else "")
    if not px:
        return f"進場 {plans.fmt(p['entry'])}"
    move = p["side"] * (px / p["entry"] - 1)
    ok = (p["side"] * (px - p["stop"]) > 0 if not p.get("soft") else px > (p.get("ins_stop") or 0)) and \
        (p["kind"] not in ("cdip", "rsi2") or px < p["exit"])  # a dip whose bounce already came is done
    age = ((now or time.time()) - datetime.fromisoformat(p["t"]).timestamp()) / 3600 + (p.get("late") or 0) if p.get("t") else 0.0
    lim = late_limit(p)
    head = f"進場 {plans.fmt(p['entry'])}，現價 {plans.fmt(px)}（{move:+.1%}），"
    if ok and lim and age > lim:
        return head + f"訊號已過 {age:.0f} 小時，研究上這麼晚才進場已不划算，沒進場的這次跳過"
    return head + ("還沒進場的話現在仍可照計畫進場" if ok else "已經走完或碰到止損，沒進場的就不要追了")


def morning_brief(snap: dict, now: datetime, earn_fn=None):
    """Local 07:30: what happened overnight, what is open, what reports today. Once a day."""
    loc = now.astimezone()
    if not (loc.hour == 7 and loc.minute >= 30 or loc.hour == 8):
        return
    key = f"brief:{loc:%Y-%m-%d}"
    if key in S["fired"]:
        return
    pl = snap.get("plans") or {}
    since = now - timedelta(hours=14)
    new = [p for p in pl.get("open", []) if datetime.fromisoformat(p["t"]) >= since]
    done = [c for c in pl.get("closed", []) if datetime.fromisoformat(c["closed"]) >= since]
    q = {s: b["mid"] for s in stream.SYMBOLS if (b := stream.quote(s))}
    q = {**{s: x["mid"] for s, x in S["q"].items()}, **q}
    parts = []
    if new:
        parts.append("新計畫：" + "、".join(f"{'多' if p['side'] > 0 else '空'} {p['name']}（{p['stats']['name']} {p['grade']} 級，{still(p, q.get(p['sym']))}）"
                                          for p in new))
    if done:
        parts.append("已結束：" + "、".join(f"{c['name']} {c['ret']:+.1%}" for c in done))
    held = [p for p in pl.get("open", []) if p not in new]
    if held:
        parts.append("持有中：" + "；".join((f"{p['name']} {p['side'] * (q[p['sym']] / p['entry'] - 1):+.1%}" if p["sym"] in q else p["name"])
                                          + f"（{plans.rule(p)}）" for p in held))
    if earn_fn:
        today = [tk for tk, times in (earn_fn() or {}).items() if any(0 <= (r - now).total_seconds() <= 86400 for r in times)
                 and S.get("us_valid", {}).get(tk)]
        if today:
            parts.append(f"24 小時內財報：{'、'.join(sorted(today)[:12])}" + ("…" if len(today) > 12 else "") + "（開盤跳空夠大會出現財報跳空計畫）")
    near = []
    for s, x in ((snap.get("levels") or {}).get("crypto") or {}).items():
        px = q.get(s)
        for k, word in (("long", "做多"), ("dip", "超跌買進")):
            if px and x.get(k) and abs(x[k] / px - 1) <= 0.02:
                near.append(f"{x['name']} {word} {plans.fmt(x[k])}（差 {x[k] / px - 1:+.1%}）")
    for s, x in ((snap.get("levels") or {}).get("us") or {}).items():
        px = q.get(s)
        if px and x.get("ok") and abs(x["buy"] / px - 1) <= 0.02 and "s199" in x and us_score(x, x["buy"]) >= 2:
            near.append(f"{x['name']} 超賣買進 {plans.fmt(x['buy'])}（差 {x['buy'] / px - 1:+.1%}）")
    if near:
        parts.append("接近訊號價位：" + "、".join(near[:10]))
    rec = [r for r in (pl.get("record") or {}).values() if r.get("alarm")]
    if rec:
        parts.append("表現警報：" + "、".join(r["name"] for r in rec))
    off = downtime(since.timestamp(), now.timestamp())
    if off >= 300:
        parts.append(f"雷達離線約 {_off_text(off)}（電腦睡眠或重啟）：期間到價的止損、止盈、限價單已用 K 線補記；這段時間出現的新訊號可能較晚通知，太晚的不會通知")
    missed = [p for p in plans.load().get("shadow", {}).values() if p.get("shadow") == "stale" and datetime.fromisoformat(p["t"]) >= since]
    if missed:  # signals found too late to act on: named, so a long sleep does not hide them
        parts.append("太晚才偵測到、這次不建議追的訊號：" + "、".join(f"{p['name']}（{p['stats']['name']} {p['grade']} 級）" for p in missed[:8])
                     + "；系統會在背景照規則追蹤它們")
    alert("watch", "digest", f"早安摘要 {loc:%m/%d}", "\n".join(parts) if parts else "昨晚沒有新計畫，也沒有接近訊號價位的市場。", key=key, cool=20 * 3600)


def pead_signals(us_fn, earn_fn, now: datetime):
    """During a US session (the first 90 minutes normally; later only if the server was down at the open): stocks that
    reported since the last close and opened 10% higher, or 7% higher while above their 60-day average, get a 15-session
    earnings-gap plan, biggest gap first (bigger gaps drifted
    more: research r21). Weaker gaps and gap-downs are only followed in the shadow book. Runs every scan of the window:
    a stock whose bar arrives late is still checked, and the plan keys keep each one to a single plan."""
    t = now.astimezone(P.ET)
    day = t.strftime("%Y-%m-%d")
    mins = t.hour * 60 + t.minute
    if t.weekday() >= 5 or not 571 <= mins <= 930:  # found after 11:00 (the server was down at the open): still a plan
        return  # research r40: entered as late as the close, the gaps still made about two thirds of the open's average
    F, E = us_fn() or {}, earn_fn() or {}
    open_t = t.replace(hour=9, minute=30, second=0, microsecond=0)
    until = us_session_end(t.date(), 14)
    todo = []
    for tk, s in us_tickers(F):
        times, f = E.get(tk), F[tk]
        if not times:
            continue
        f = f[f.index <= pd.Timestamp(t.date())]
        if len(f) < 70 or f.index[-1].strftime("%Y-%m-%d") != day:
            continue  # today's bar (with its open) is not in yet
        prev = f.index[-2]
        prev_close_t = datetime.combine(prev.date(), datetime.min.time()).replace(hour=16, tzinfo=P.ET)
        if not any(prev_close_t <= r.astimezone(P.ET) <= open_t for r in times):
            continue
        o, c0 = float(f.o.iloc[-1]), float(f.c.iloc[-2])
        gap = o / c0 - 1
        up = c0 > f.c.iloc[-61:-1].mean()
        q = stream.quote(s) or S["q"].get(s)
        px = q["mid"] if q else o
        a = plans.atr(pd.DataFrame({"High": f.h, "Low": f.l, "Close": f.c}).iloc[:-1])
        key = f"plan:{s}:{day}"
        if key in S["fired"]:
            continue
        if gap >= 0.10 or (gap >= 0.07 and up):
            p = plans.pead_plan(s, tk, px, a, gap, until)
            if mins > 660:
                p["late"] = round((mins - 570) / 60, 1)  # hours after the open
            todo.append((-gap, p, not plans.get_open(s), "busy", key, f"買進機會：{tk}（{p['stats']['name']} {p['grade']} 級，跳空 {gap:+.0%}）"))
        elif gap >= 0.07:
            todo.append((0, plans.pead_plan(s, tk, px, a, gap, until), False, "pead_weak", key, ""))
        elif gap <= -0.07:
            todo.append((0, plans.pead_plan(s, tk, px, a, gap, until, side=-1), False, "pead_down", key, ""))
    for _, p, live, reason, key, title in sorted(todo, key=lambda x: x[0]):
        _start(plans.resize(p) if live else p, live, reason, key, title)


def pead_heads_up(us_fn, earn_fn, now: datetime):
    """Evenings after a report (16:05-20:00 New York) or before a pre-open report's session: a stock perp already 7% or
    more above today's official close gets one heads-up, since the gap may set up an earnings-gap plan at the open."""
    t = now.astimezone(P.ET)
    mins = t.hour * 60 + t.minute
    if t.weekday() >= 5 or not (965 <= mins <= 1200 or 240 <= mins <= 565):
        return
    F, E = us_fn() or {}, earn_fn() or {}
    for tk, s in us_tickers(F):
        times, f = E.get(tk), F[tk]
        c = f.c.dropna()
        if not times or not len(c):
            continue
        last_close_day = c.index[-1].date()
        close_t = datetime.combine(last_close_day, datetime.min.time()).replace(hour=16, tzinfo=P.ET)
        rep = [r for r in times if close_t - timedelta(minutes=5) <= r.astimezone(P.ET) <= now]
        q = stream.quote(s) or S["q"].get(s)
        if not rep or not q:
            continue
        g = q["mid"] / float(c.iloc[-1]) - 1
        if g >= 0.07:
            eve = mins >= 965  # an after-close report, priced the same evening (research r26)
            alert("watch", "plan", f"財報後盤後大漲：{tk} {g:+.1%}",
                  f"{tk} 在 {rep[0].astimezone():%m/%d %H:%M}（本地）發布財報，Pionex 合約現在比收盤 {plans.fmt(float(c.iloc[-1]))} 高 {g:.1%}。"
                  "明天開盤若跳空 ≥10%（或股價在 60 日線上時 ≥7%），系統會發出「財報跳空延續」計畫：開盤買進、持有 15 個交易日、2.5 倍 ATR 停損，"
                  "歷史平均每筆 +3.2%。" + ("Pionex 近一年 16 次類似情況（晚上已漲 7% 以上）：隔天開盤平均再高約 4%、全部形成跳空，晚上進場持有 15 天平均 +6.3%"
                  "（開盤進場 +2.2%）。樣本還小，系統會在背景追蹤晚上進場的結果；想提早布局可以先用一半倉位，開盤確認後再補。" if eve
                  else "盤前價格常有大幅來回，等開盤確認。"), key=f"pead-pre:{s}:{last_close_day}", cool=86400, sym=s)
            if eve:  # follow the evening entry in the shadow book until the evidence decides
                until = us_session_end(t.date(), 15)
                a = plans.atr(pd.DataFrame({"High": f.h, "Low": f.l, "Close": f.c}).loc[c.index])
                _start(plans.pead_plan(s, tk, q["mid"], a, g, until), False, "pead_eve", f"pead-eve:{s}:{last_close_day}", "")


def us_points(x: dict, px: float) -> int:
    """The stock's own part of plans.rsi2_score for a close at px: > 6% above the 200-day, a 5-day drop of 2.5 ATR."""
    return plans.rsi2_score(99.0, px / ((x["s199"] + px) / 200) - 1, (px / x["c5"] - 1) / (x["atr"] / px)) if x["atr"] > 0 else 0


def us_score(x: dict, px: float) -> int:
    """plans.rsi2_score of a stock closing at px, with SPY at its live perp price (or its last close)."""
    spy, sp = S.get("us_spy_c"), mid("SPYX_USDT_PERP")
    r2 = float(plans.rsi(pd.concat([spy, pd.Series([sp])], ignore_index=True) if sp else spy, 2).iloc[-1]) if spy is not None and len(spy) > 3 else 50.0
    return us_points(x, px) + int(r2 < 30)


def us_levels(us_fn, now: datetime) -> dict:
    """For the next US close: the price at or under which each stock's RSI(2) dips below 5 while staying above its
    200-day (the buy point of the dip plan), refreshed once per completed session."""
    F = us_fn() or {}
    spy = F.get("SPY")
    if spy is None:
        return {}
    sc = bots.completed(spy.c.dropna(), "us", now)
    key = sc.index[-1].strftime("%Y-%m-%d") if len(sc) else ""
    if S.get("us_lv_day") == key:
        return S["us_lv"]
    spy_up = len(sc) >= 200 and sc.iloc[-1] > sc.iloc[-200:].mean()
    out = {}
    for tk, s in us_tickers(F):
        c = bots.completed(F[tk].c.dropna(), "us", now)
        if len(c) < 210:
            continue
        buy, floor = plans.rsi2_trigger(c), float(c.iloc[-199:].mean())  # close > its 200-day  <=>  close > mean of the prior 199
        cond_now = c.iloc[-1] > c.iloc[-200:].mean() and plans.rsi(c, 2).iloc[-1] < 5
        hl = F[tk].loc[c.index]
        x = {"name": tk, "buy": buy, "floor": floor, "last": float(c.iloc[-1]), "s199": float(c.iloc[-199:].sum()), "c5": float(c.iloc[-5]),
             "atr": plans.atr(pd.DataFrame({"High": hl.h, "Low": hl.l, "Close": hl.c}))}
        x["pts"] = us_points(x, buy)
        why = ("SPY 在 200 日線下，暫停" if not spy_up else "已在超賣區，等下一次" if cond_now
               else "股價會跌破 200 日線，不買" if buy <= floor else "5 日跌幅不深、貼近 200 日線，分數不夠" if x["pts"] == 0 else "")
        out[s] = {**x, "ok": not why, "why": why}
    S["us_lv"], S["us_lv_day"], S["us_spy_c"] = out, key, sc
    return out


def crypto_levels() -> dict:
    """For the next crypto close: the closes that would start a plan (trend long above / short below, dip buy below)
    or end the open one."""
    btc = S["trend"].get("BTC_USDT_PERP", {})
    out = {}
    for c in PLAN_COINS:
        s = f"{c}_USDT_PERP"
        tr = S["trend"].get(s)
        if not tr or "up200" not in btc:
            continue
        op = plans.get_open(s)
        x = {"name": c, "now": mid(s)}
        if op:
            x["exit"] = {"px": op.get("exit") or op["stop"], "above": op["kind"] == "cdip" or op["side"] < 0, "kind": op["kind"]}
        else:
            if btc["up200"] and tr["held"] < 1:
                x["long"] = max(tr["trig"])
            if btc["up200"] and not tr.get("dip") and tr.get("dip_buy", 0) > tr.get("floor", float("inf")):
                x["dip"] = tr["dip_buy"]
        out[s] = x
    return out


def weekend_signals(now: datetime, us_fn=None):
    """Saturday noon to Sunday 17:00 New York: fade a stock perp that sits 2.5% or more from Friday's close, if it has
    stayed there for five minutes (one stray print is not a weekend move). One trade per stock per weekend. Every
    validated Pionex stock perp (research r3d: the rule held out of sample on 88 perps it was not designed on); Friday's
    close from the daily frames, prices from the stream or the 20-second REST scan, the 5-minute check from SNAPS."""
    if not plans.weekend_window(now):
        return
    until = plans.monday_0900(now)
    F = (us_fn() or {}) if us_fn else {}
    names = us_tickers(F) if F else [(tk, stream.PERP[tk]) for tk in stream.STOCKS]
    t_now = now.timestamp()
    for tk, s in names:
        q = stream.quote(s) or S["q"].get(s)
        if F:
            c = bots.completed(F[tk].c.dropna(), "us", now)
            ref = (float(c.iloc[-1]), c.index[-1].strftime("%m/%d")) if len(c) else None
        else:
            ref = S["ref"].get(s)
            ref = (ref[0], ref[1].replace(" 收盤", "")) if ref else None
        if not q or not ref:
            continue
        w = q["mid"] / ref[0] - 1
        r5 = stream.change(s, 300) if stream.quote(s) else move(s, {s: q}, t_now, 5)[0]
        old = q["mid"] / (1 + r5) / ref[0] - 1 if r5 is not None else None
        key = f"weekend:{s}:{until:%Y-%m-%d}"
        if abs(w) < plans.WEEKEND["th"] or old is None or abs(old) < plans.WEEKEND["th"] or (old > 0) != (w > 0) or key in S["fired"] or plans.get_open(s):
            continue
        p = plans.weekend_plan(s, tk, q["mid"], ref[0], ref[1], until)
        thin = q.get("spread", 0) > 0.003  # a thin weekend book: not offered, but followed so the filter's cost is measured
        if thin:
            p["spread"] = q["spread"]
        _start(p, not thin, "spread" if thin else "", key, "", cool=4 * 86400)


# ---------------------------------------------------------------- the user's price alerts
def price_alerts() -> list:
    with LOCK:
        if "palerts" not in S:
            try:
                S["palerts"] = json.loads(PRICE.read_text(encoding="utf-8"))
            except (FileNotFoundError, ValueError):
                S["palerts"] = []
        return S["palerts"]


def _save_prices():
    DIR.mkdir(exist_ok=True)
    tmp = PRICE.with_suffix(".tmp")
    tmp.write_text(json.dumps(S["palerts"], ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, PRICE)


def add_price_alert(sym: str, px: float, now_px: float | None = None, note: str = "") -> dict:
    """One-shot alert when sym trades through px; the side (up / down) comes from where the price is now."""
    now_px = now_px or mid(sym)
    if not now_px:
        raise ValueError("拿不到這個市場的即時價格，稍後再試")
    if not 0 < px < now_px * 10:
        raise ValueError("價格不合理")
    with LOCK:
        xs = price_alerts()
        if len(xs) >= 100:
            raise ValueError("提醒最多 100 個，先刪掉一些")
        x = {"id": int(time.time() * 1000), "sym": sym, "px": float(px), "side": 1 if px > now_px else -1, "from": now_px,
             "t": datetime.now(UTC).isoformat(timespec="seconds"), "note": note[:60]}
        xs.append(x)
        _save_prices()
    return x


def del_price_alert(aid: int) -> bool:
    with LOCK:
        xs = price_alerts()
        keep = [x for x in xs if x["id"] != aid]
        if len(keep) == len(xs):
            return False
        S["palerts"] = keep
        _save_prices()
        return True


def check_price_alerts(q: dict, now: float):
    """Every second: fire and drop the alerts the price has reached."""
    hit = [x for x in price_alerts() if (p := q.get(x["sym"])) and (p >= x["px"] if x["side"] > 0 else p <= x["px"])]
    for x in hit:
        name = short(x["sym"])
        alert("action", "price", f"{name} 到價 {plans.fmt(x['px'])}",
              f"{name} 現價 {plans.fmt(q[x['sym']])}，{'漲到' if x['side'] > 0 else '跌到'}你設定的 {plans.fmt(x['px'])}"
              f"（設定時 {plans.fmt(x['from'])}）。" + (f"備註：{x['note']}" if x.get("note") else ""), key=f"price:{x['id']}", sym=x["sym"])
        del_price_alert(x["id"])


def plan_exits(q: dict, now: float):
    """Stops, targets and time exits of every open plan, every second."""
    for r in plans.check(q, now):
        if not r.get("shadow"):
            _plan_event(r)


def _plan_event(r: dict):
    k = f"plan-{r['why']}:{r['sym']}:{r['t']}"
    off = f"（系統離線期間，本地約 {plans._local(r.get('closed') or r['t'])}）" if r.get("offline") else ""
    if r["why"] == "fill":
        alert("watch", "plan", f"成交 {r['name']}｜限價 {plans.fmt(r['limit'])}｜現在掛保險止損 {plans.fmt(r['ins_stop'])}",
              plans.fill_text(r) + (f"\n成交時間：{off.strip('（）')}" if off else ""), key=k, sym=r["sym"])
    elif r["why"] == "nofill":
        alert("watch", "plan", f"取消掛單 {r['name']}｜72 小時沒成交", plans.cancel_text(r, "限價買單 72 小時內沒有成交，計畫結束。"), key=k, sym=r["sym"])
    else:
        stop = r.get("ins_stop") or r["stop"]
        word, reason = {"stop": ("觸及止損", f"價格 {plans.fmt(r['exit_px'])} 碰到{'保險' if r.get('ins_stop') else ''}止損 {plans.fmt(stop)}{off}"),
                        "tp": ("達到止盈", f"價格 {plans.fmt(r['exit_px'])} 到了止盈 {plans.fmt(r.get('target') or r['exit_px'])}{off}"),
                        "time": ("時間到", "持有時間到")}[r["why"]]
        alert("action" if r["why"] == "stop" else "watch", "plan", plans.close_title(r, word), plans.close_text(r, reason, auto=r["why"] != "time"),
              key=k, sym=r["sym"])


GAP_IV = (("1M", 60), ("5M", 300), ("15M", 900), ("60M", 3600), ("4H", 14400), ("1D", 86400))


def _gap_bars(sym: str, a: float, b: float) -> tuple:
    """Pionex candles over [a, b], the finest interval one request (500) covers: (span, [(t, o, h, l, c)]), oldest first."""
    iv, span = next(((iv, sp) for iv, sp in GAP_IV if (b - a) / sp <= 480), GAP_IV[-1])
    end = int(min(b + span, time.time() - 1) * 1000)  # the candle holding b too; Pionex refuses an endTime in the future
    ks = P._get(f"/market/klines?symbol={sym}&interval={iv}&endTime={end}&limit=500")["klines"]
    return span, sorted((k["time"] / 1000, float(k["open"]), float(k["high"]), float(k["low"]), float(k["close"])) for k in ks)


def catch_up_pass(now: float):
    """Plans nobody watched for a while (server down, Mac asleep, network out) get the candles of that gap replayed,
    so a stop, take-profit or buy limit that filled on Pionex meanwhile is recorded where and when it filled. A gap
    whose candles cannot be had for a day is let go (the plan stays as the live check found it)."""
    bars = {}
    for shadow, sym, a, b in plans.gaps():
        try:
            bars[(shadow, sym)] = _gap_bars(sym, a, b)
        except Exception as e:  # still offline: next scan
            log.warning("gap candles %s: %s", sym, e)
            if now - b > 86400:
                bars[(shadow, sym)] = (60, [])
    for r in plans.catch_up(bars, now) if bars else []:
        if not r.get("shadow"):
            _plan_event(r)


def stock_refs(stock_fn, now: datetime) -> dict:
    """Last official close of every streamed stock: the base its 24/7 exchange price is compared with."""
    C, out = stock_fn(), {}
    for t in stream.STOCKS:
        if C is not None and t in C:
            done = bots.completed(C[t].dropna(), "us", now)
            if len(done):
                out[stream.PERP[t]] = (float(done.iloc[-1]), f"{done.index[-1]:%m/%d} 收盤")
    return out


# Minimum move before a shock counts, by window in minutes (alts swing 1% in five minutes on an ordinary day).
SHOCK_FLOOR = {"c": {False: {5: 0.02, 15: 0.03}, True: {5: 0.012, 15: 0.02}},
               "s": {False: {5: 0.015, 15: 0.02}, True: {5: 0.008, 15: 0.012}}}  # single stocks: 1% in 5 minutes was routine noise
SHOCK_EVERY = 1800  # one shock alert per market per half hour, whichever way it moves


def us_opening(now: float) -> bool:
    """The first half hour of the US session, when stocks reprice the overnight news: big moves are normal there."""
    t = datetime.fromtimestamp(now, P.ET)
    return t.weekday() < 5 and 570 <= t.hour * 60 + t.minute < 600


def shock_alerts(shocks: list):
    """Three or more markets jumping the same way at once is one market move: one alert, not one per coin."""
    for sign in (1, -1):
        grp = [x for x in shocks if (x["r"] > 0) == (sign > 0)]
        if len(grp) >= 3:
            word = "急漲" if sign > 0 else "急跌"
            alert("action", "market", f"多個持有市場同步{word}（{len(grp)} 個）",
                  "、".join(f"{x['name']} {x['r']:+.1%}" for x in sorted(grp, key=lambda x: -abs(x["r"]))[:8])
                  + f"（{max(x['mins'] for x in grp)} 分鐘內）。這是整體市場的波動，不是單一部位的問題；歷史上這類急動之後延續和反轉差不多。",
                  key=f"sync:{sign}", cool=1800, sym=grp[0]["s"], side=sign, px=grp[0]["px"])
            continue
        for x in grp:
            if time.time() - S["fired"].get(f"shock-any:{x['s']}", 0.0) < SHOCK_EVERY:
                continue  # this market already alerted within the half hour, either way
            S["fired"][f"shock-any:{x['s']}"] = time.time()
            alert("action", "shock", f"{x['name']} {x['mins']} 分鐘{'急漲' if x['r'] > 0 else '急跌'} {x['r']:+.1%}",
                  f"約 {abs(x['z']):.0f} 倍的正常波動。" + (f"持有於：{'、'.join(x['who'])}。" if x["who"] else "大盤指標，常帶動整個加密市場。")
                  + f"歷史上這種急動之後 1 小時，延續的機率約 {SHOCK_CONT_1H[x['kind']]:.0%}，和反轉差不多：這是風險提醒，不是追價或搶反彈的訊號。",
                  key=f"shock:{x['s']}:{x['r'] > 0}", sym=x["s"], side=1 if x["r"] > 0 else -1, px=x["px"])


def fast(cr_fn, bot_fn, now: float | None = None):
    """One pass over streamed quotes: shock alerts within seconds, instant trigger crossings, and the live board."""
    now = now or time.time()
    rows, shocks = [], []
    for s in stream.SYMBOLS:
        b = stream.quote(s)
        if not b:
            continue
        name, kind = stream.NAME[s]
        st, who = S["stats"].get(s, {}), S["held"].get(s, {}).get("who", [])
        base, label = S["ref"].get(s) or (st.get("open"), "24 小時")
        m5, m15, h1 = (stream.change(s, w, now) for w in (300, 900, 3600))
        dv = st.get("dvol")
        z5, z15 = ((r / (dv * math.sqrt(mins / 1440)) if r is not None and dv else None) for r, mins in ((m5, 5), (m15, 15)))
        rows.append({"s": s, "n": name, "k": kind, "px": b["mid"], "chg": b["mid"] / base - 1 if base else None, "base": label,
                     "m5": m5, "h1": h1, "z": z15 if z15 is not None else z5, "sp": b["spread"],
                     "imb": (b["bq"] - b["aq"]) / (b["bq"] + b["aq"]) if b["bq"] + b["aq"] else None, "held": bool(who),
                     **(board_trend(s, b["mid"], datetime.fromtimestamp(now, UTC)) if kind == "c" else {})})
        if kind == "t" or b["spread"] > 0.003:
            continue  # spot tokens move with their perp (checked there); a wide book makes fake jumps
        holders = sorted(set(who) | set(S["held"].get(s.replace("_USDT_PERP", "_USDT"), {}).get("who", [])))
        lead = name in ("BTC", "ETH")
        fl = SHOCK_FLOOR[kind if kind == "c" else "s"][lead]
        if kind != "c" and us_opening(now):
            fl = {k: 3 * v for k, v in fl.items()}  # opening repricing: only a truly outsized move counts
        for mins, r, zz in ((5, m5, z5), (15, m15, z15)):
            if r is not None and zz is not None and ((holders and abs(zz) >= 4 and abs(r) >= fl[mins]) or
                                                     (lead and abs(zz) >= 5 and abs(r) >= 1.5 * fl[mins])):
                shocks.append({"s": s, "name": name, "kind": kind, "mins": mins, "r": r, "z": zz, "who": holders, "px": b["mid"]})
                break  # one window per market per pass
    shock_alerts(shocks)
    try:
        q_ = _mids(now)
        plan_exits(q_, now)
        check_price_alerts(q_, now)
    except Exception as e:
        log.warning("plan exits failed: %s", e)
    # a strategy leg crossed its trigger: redo the trigger map now instead of at the next scan
    q = {**S["q"], **{s: b for s in stream.SYMBOLS if (b := stream.quote(s))}}
    if S["ST"] is not None and any(not c["lo"] <= q[c["sym"]]["mid"] <= c["hi"] for c in S["legs"].values() if c.get("sym") in q):
        S["snap"] = {**S["snap"], "triggers": triggers(S["ST"], q, cr_fn, bot_fn, datetime.fromtimestamp(now, P.ET))}
    extra = {"spark": {s: stream.spark(s) for s in stream.SYMBOLS}} if LIVE["v"] % 10 == 0 else {}
    LIVE["json"] = json.dumps({"t": now, "health": stream.health(), "rows": rows, **extra}, separators=(",", ":"), allow_nan=False)
    LIVE["v"] += 1


def heartbeat(now: float):
    """Every scan. A gap since the last one longer than the plans' GAP_S means the radar was not running (server off,
    Mac asleep): logged to data/downtime.jsonl so the morning brief and the weekly review can say how long nobody was
    watching. The time is also kept on disk (every 30 seconds) to measure the gap across a restart."""
    last = S.get("beat") or _read_beat()
    if last and now - last > plans.GAP_S:
        DIR.mkdir(exist_ok=True)
        with DOWN.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"from": round(last), "to": round(now)}) + "\n")
    S["beat"] = now
    if now - S.get("beat_w", 0.0) >= 30:
        DIR.mkdir(exist_ok=True)
        BEAT.write_text(f"{now:.0f}", encoding="utf-8")
        S["beat_w"] = now


def _read_beat() -> float | None:
    try:
        return float(BEAT.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def downtime(since: float, until: float | None = None) -> float:
    """Seconds the radar was not running between since and until (data/downtime.jsonl)."""
    until = until or time.time()
    try:
        rows = [json.loads(x) for x in DOWN.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (FileNotFoundError, ValueError):
        return 0.0
    return sum(max(0.0, min(r["to"], until) - max(r["from"], since)) for r in rows)


def _off_text(sec: float) -> str:
    h, m = divmod(round(sec / 60), 60)
    return f"{h} 小時 {m} 分" if h else f"{m} 分鐘"


def _mids(now: float) -> dict:
    """Every Pionex market's mid from the last scan, streamed quotes on top. Scan quotes over a minute old are left out:
    a failing scan keeps its old quotes, and those must not pass for live prices (the plans would look watched)."""
    q = {s: x["mid"] for s, x in S["q"].items()} if now - S.get("q_t", 0.0) <= 60 else {}
    q.update({s: b["mid"] for s in stream.SYMBOLS if (b := stream.quote(s))})
    return q


def _fast_loop(cr_fn, bot_fn):
    while True:
        t0 = time.time()
        try:
            fast(cr_fn, bot_fn)
        except Exception as e:
            log.warning("radar stream pass failed: %s", e)
        time.sleep(max(0.2, FAST - (time.time() - t0)))


# ---------------------------------------------------------------- the loop
def scan(tok_fn, cr_fn, bot_fn, stock_fn=None, now: float | None = None, us_fn=None, earn_fn=None):
    now = now or time.time()
    try:
        heartbeat(now)
    except OSError as e:
        log.warning("heartbeat failed: %s", e)
    dt = datetime.fromtimestamp(now, P.ET)
    t0 = time.time()
    q = books()
    S["q_t"] = now
    lat = (time.time() - t0) * 1000
    for s in stream.SYMBOLS:  # fresher streamed quotes win
        if b := stream.quote(s):
            q[s] = b
    if now - S["slow_t"] >= SLOW:
        _slow(now)
        try:
            score_alerts(now)
        except Exception as e:
            log.warning("alert scoring failed: %s", e)
        try:
            market_record(now, us_fn, earn_fn)
        except Exception as e:
            log.warning("market record failed: %s", e)
    if not SNAPS or now - SNAPS[-1][0] >= 60:
        SNAPS.append((now, {s: x["mid"] for s, x in q.items()}))
    snap = {"t": dt.isoformat(timespec="seconds"), "lat_ms": round(lat), "n": len(q), "us_open": us_open(dt),
            "history_min": round((now - SNAPS[0][0]) / 60), "errors": [], "stream": stream.health()}
    ST = states()
    held = held_symbols(ST)
    S.update(ST=ST, q=q, held=held)
    try:
        catch_up_pass(now)  # before the signals: a plan closed while offline must not block today's new one
    except Exception as e:
        log.warning("gap replay failed: %s", e)
    if stock_fn:
        try:
            S["ref"] = stock_refs(stock_fn, dt)
        except Exception as e:
            snap["errors"].append(f"refs: {e}")
    try:
        trend_states(dt)
    except Exception as e:  # a missing trend column is cosmetic: never block the scan
        log.warning("trend states failed: %s", e)
    for name, f in (("trend signals", lambda: trend_signals(dt)), ("us signals", lambda: us_fn and us_signals(us_fn, dt)),
                    ("earnings signals", lambda: us_fn and earn_fn and pead_signals(us_fn, earn_fn, dt)),
                    ("earnings heads-up", lambda: us_fn and earn_fn and pead_heads_up(us_fn, earn_fn, dt)),
                    ("weekend signals", lambda: weekend_signals(dt, us_fn))):
        try:
            f()
        except Exception as e:
            log.warning("%s failed: %s", name, e)
            snap["errors"].append(f"{name}: {e}")
    snap["plans"] = {**plans.record(), "market": S.get("mkt_rec")}
    try:
        bad = input_checks(dt, earn_fn)
        snap["errors"] += bad
        if bad:
            alert("watch", "health", "訊號資料異常", "；".join(bad) + "。通常是資料來源暫時出問題，持續的話請檢查網路或重新啟動。",
                  key="inputs", cool=12 * 3600)
    except Exception as e:
        log.warning("input checks failed: %s", e)
    try:
        plan_alarms(snap["plans"]["record"], dt, snap["plans"]["shadow"], snap["plans"]["learn"]["events"])
    except Exception as e:
        log.warning("plan alarms failed: %s", e)
    try:
        soon = []
        if earn_fn:
            for tk, times in (earn_fn() or {}).items():
                nxt = [r for r in times if dt <= r.astimezone(P.ET) <= dt + timedelta(days=14)]
                if nxt and tk in S.get("us_valid", {}) and S["us_valid"][tk]:
                    soon.append({"name": tk, "sym": f"{tk}X_USDT_PERP", "t": nxt[0].isoformat()})
        snap["levels"] = {"crypto": crypto_levels(), "us": us_levels(us_fn, dt) if us_fn else {},
                          "btc_up": S["trend"].get("BTC_USDT_PERP", {}).get("up200"), "earnings": sorted(soon, key=lambda x: x["t"])}
    except Exception as e:
        log.warning("signal levels failed: %s", e)
    for name, f in (("accounts", lambda: accounts(ST, q)),
                    ("review", lambda: weekly_review(dt, lambda: fund.tracking(ST["fund"], tok_fn(), cr_fn()) if ST["fund"] else None)),
                    ("market", lambda: market(q, now, held)),
                    ("triggers", lambda: triggers(ST, q, cr_fn, bot_fn, dt)), ("rebal", lambda: rebalance_preview(ST, tok_fn, dt)),
                    ("gaps", lambda: gaps(q, tok_fn, bot_fn, dt, held))):
        try:
            snap[name] = f()
        except Exception as e:  # one broken watcher must not blind the others
            log.warning("radar %s failed: %s", name, e)
            snap["errors"].append(f"{name}: {e}")
    if now - S.get("health_t", 0) >= 600:
        try:
            S["health"] = fund_health(ST, q, tok_fn, cr_fn)
            S["health_t"] = now
            health_alerts(S["health"])
        except Exception as e:
            log.warning("fund health failed: %s", e)
    snap["health"] = S.get("health")
    try:
        snap["focus"] = focus(snap, dt)
    except Exception as e:
        log.warning("radar focus failed: %s", e)
    try:
        morning_brief(snap, dt, earn_fn)
    except Exception as e:
        log.warning("morning brief failed: %s", e)
    loc = datetime.fromtimestamp(now).astimezone()
    if not REVIEW["busy"] and (review.due(loc) or review.redo(loc)):  # after the gap replay and the signals, so the day's closes are all in
        REVIEW["busy"] = True
        threading.Thread(target=_review_job, args=(loc,), daemon=True, name="daily-review").start()
    S["snap"] = snap


REVIEW = {"busy": False, "history": None, "closes": None}  # the app sets history (the rules replayed per market) and closes


def _review_sources() -> dict:
    """What review.build reads, gathered once per catch-up: the plan book, every paper account, the whole alert log
    (the in-memory one keeps only the last 500), the radar's downtime, live prices for the open plans."""
    ST = states()
    accts = [("fund", "多策略組合", ST["fund"]), ("paper", "趨勢動能前五", ST["paper"])] + [(f"bot-{b}", c["name"], ST["bots"][b]) for b, c in E.BOTS.items()]
    try:
        al = [json.loads(x) for x in LOG.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (FileNotFoundError, ValueError):
        with LOCK:
            al = list(ALERTS)
    marks = {s: b["mid"] for s, b in (S.get("q") or {}).items() if b.get("mid")}
    marks.update({s: b["mid"] for s in stream.SYMBOLS if (b := stream.quote(s))})
    return {"book": plans.load(), "accts": accts, "alerts": al, "downtime": downtime, "history": REVIEW["history"],
            "closes": REVIEW["closes"], "marks": marks}


def _review_job(now: datetime):
    """Every due daily review, oldest first; the latest one (or yesterday's) is pushed when it holds live or major items."""
    try:
        for rec in review.ensure(now, _review_sources):
            if rec.get("push") and date.fromisoformat(rec["date"]) >= now.date() - timedelta(days=review.NARRATE_DAYS):
                title, body = review.notice(rec)
                alert("watch", "daily", title, body, key=f"daily-review:{rec['date']}", cool=30 * 86400)
    except Exception as e:  # a failed review must never stop the radar; the next scan tries again
        log.warning("daily review failed: %s", e)
    finally:
        REVIEW["busy"] = False


def run(tok_fn, cr_fn, bot_fn, stock_fn=None, us_fn=None, earn_fn=None):
    load_log()
    threading.Thread(target=_fast_loop, args=(cr_fn, bot_fn), daemon=True, name="radar-fast").start()
    while True:
        t0 = time.time()
        try:
            scan(tok_fn, cr_fn, bot_fn, stock_fn, us_fn=us_fn, earn_fn=earn_fn)
        except Exception as e:  # network hiccup: keep the last snapshot, try again next round
            log.warning("radar scan failed: %s", e)
            S["snap"] = {**S["snap"], "stale": str(e)}
        time.sleep(max(2.0, SCAN - (time.time() - t0)))


def view() -> dict:
    return {"snap": S["snap"], "alerts": recent()[::-1], "cfg": cfg(), "scan_s": SCAN, "score": scorecard()}
