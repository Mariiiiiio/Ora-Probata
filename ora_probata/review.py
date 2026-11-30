"""每日復盤: one record per day, built at 21:00 London from the raw records (research/review_loop_design.md).

The window runs from the previous day's 21:00 to this day's 21:00 on this machine's clock: the US session that just
closed and the crypto close of the night before. A day with nothing in it gets an empty marker, so the catch-up after a
sleep or a restart never builds it twice. The numbers come from the plan book, the paper-account files, the alert log,
the growth reports and the downtime log; the learning rules' states and changes from plans.learn_state. Claude writes a
short paragraph from the record's own text; a number in it that the text does not contain hides the paragraph."""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import chat
from . import learn
from . import plans

DIR = Path(__file__).parent.parent / "data" / "review"
DOWN = Path(__file__).parent.parent / "data" / "downtime.jsonl"
OUTCOMES = Path(__file__).parent.parent / "data" / "outcomes.jsonl"
CUTOFF = 21  # local hour: after the US close (16:00 New York is 20:00 or 21:00 here), with the crypto close inside the window
CATCH_UP = 7  # days a sleeping laptop or a stopped server may miss and still get their reviews
NARRATE_DAYS = 1  # a catch-up older than yesterday gets no paragraph: it would be written long after the fact
NARRATE_TIMEOUT = 180
RETRY = ("failed", "skipped")  # a paragraph stopped by a usage limit or a missing Claude is tried again while the day is recent
RETRY_GAP = timedelta(hours=1)
RETRY_MAX = 3  # attempts in all, the first included
V = 1
LABEL = "復盤整理的是模擬紀錄，不構成投資建議"
CLASS = ("資料錯誤", "執行落差", "規則可能失效", "正常波動")
BIG_LOSS_R = -1.5  # a closed plan losing this many times its planned risk is a major event
DD_STEP = 0.05  # an account's drawdown crossing a new 5% level during the day is a major event
WHY = {"signal": "訊號出場", "stop": "止損", "tp": "止盈", "time": "時間到", "fill": "成交", "nofill": "沒成交"}
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def path(d: date) -> Path:
    return DIR / f"{d:%Y-%m-%d}.json"


def window(d: date) -> tuple:
    """(start, end] of day d's review, aware datetimes on this machine's clock (DST handled by the local zone)."""
    p = d - timedelta(days=1)
    return datetime(p.year, p.month, p.day, CUTOFF).astimezone(), datetime(d.year, d.month, d.day, CUTOFF).astimezone()


def due(now: datetime) -> list:
    """Days whose window has closed, within the catch-up span, with no record yet (oldest first)."""
    today = now.astimezone().date()
    return [d for d in (today - timedelta(days=i) for i in range(CATCH_UP, -1, -1)) if window(d)[1] <= now and not path(d).exists()]


def redo(now: datetime) -> list:
    """Recent reviews (today's and yesterday's) whose paragraph failed or was skipped, due another try (oldest first)."""
    today = now.astimezone().date()
    out = []
    for d in (today - timedelta(days=i) for i in range(NARRATE_DAYS, -1, -1)):
        r = load(d.isoformat())
        n = (r or {}).get("narrative") or {}
        last = _t(n.get("at")) or _t((r or {}).get("made"))
        if n.get("status") in RETRY and n.get("tries", 1) < RETRY_MAX and last and now - last >= RETRY_GAP:
            out.append(d)
    return out


def _t(iso: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(iso) if iso else None
    except ValueError:
        return None


def _inside(iso: str | None, a: datetime, b: datetime) -> bool:
    t = _t(iso)
    return t is not None and a < t <= b


def _kind_name(k: str) -> str:
    R = plans.EXPECT[k]
    return f"{R['name']} {R['grade']} 級" if k.startswith(("trend", "cdip")) else R["name"]


def rule_check(p: dict, hist: list | None) -> dict:
    """The plan against the same rules replayed on its market's daily bars (plans.crypto_history / us_history): the
    trade with the same kind and signal day, then entry, exit reason and return (the live-pipeline replays' tolerances).
    A late entry is an execution difference, not a breach, so its entry price is not compared."""
    if not hist:
        return {"status": "未核對", "detail": "這類訊號沒有逐日重放，或這次取不到 K 線"}
    day = p.get("day")
    if not day:
        return {"status": "未核對", "detail": "計畫沒有記下訊號日"}
    us = p["kind"] == "rsi2"
    want = {day} if us else {day, (date.fromisoformat(day) - timedelta(days=1)).isoformat()}
    sig = lambda t: pd.Timestamp(t.get("ts") or t["t0"], unit="ms").strftime("%Y-%m-%d")  # noqa: E731
    cands = [t for t in hist if t.get("kind") == p["kind"] and sig(t) in want]
    if not cands:
        return {"status": "不一致", "detail": f"同一天（{day}）的規則重放沒有這筆訊號"}
    t = cands[0]
    if t.get("open"):
        return {"status": "未核對", "detail": "規則重放裡這筆還沒出場"}
    bad = []
    tol = 0.005 if us else 1e-6  # the US perp is bought near the official close, the crypto plan at the close itself
    if not p.get("late") and t.get("p0") and abs(p["entry"] / t["p0"] - 1) > tol:
        bad.append(f"進場 {plans.fmt(p['entry'])}，重放 {plans.fmt(t['p0'])}")
    if t.get("why") and p.get("why") != t.get("why"):
        bad.append(f"出場原因 {p.get('why')}，重放 {t.get('why')}")
    if t.get("ret") is not None and abs(p["ret"] - t["ret"]) > 0.02:
        bad.append(f"報酬 {p['ret']:+.2%}，重放 {t['ret']:+.2%}")
    return {"status": "不一致", "detail": "；".join(bad)} if bad else {"status": "一致", "detail": "和規則重放相同"}


def trade(p: dict, hist: list | None = None) -> dict:
    """One closed live plan: planned and actual prices, lateness, R, MFE/MAE, the return recomputed from its own prices,
    and the rule check."""
    entry, side = p["entry"], p["side"]
    risk = abs(entry - p["stop"]) / entry if p.get("stop") else None
    per_r = (lambda x: x / risk if risk and x is not None else None)  # noqa: E731
    mfe = side * (p["best"] / entry - 1) if p.get("best") else None
    mae = side * (p["worst"] / entry - 1) if p.get("worst") else None
    row = {"sym": p["sym"], "name": p.get("name") or p["sym"], "key": plans.key(p), "kind": _kind_name(plans.key(p)) if plans.key(p) in plans.EXPECT else p["kind"],
           "side": side, "plan_px": p.get("plan_px") or p.get("signal_px") or entry, "entry": entry, "stop": p.get("stop"), "exit_px": p.get("exit_px"),
           "why": p.get("why"), "t": p.get("t"), "closed": p.get("closed"), "days": p.get("days"), "late_h": p.get("late") or 0.0,
           "ret": p["ret"], "R": per_r(p["ret"]), "mfe": mfe, "mae": mae, "mfe_R": per_r(mfe), "mae_R": per_r(mae),
           "live_cut": bool(p.get("live_cut")), "promoted": p.get("promoted"), "gap": bool(p.get("gap_from") or p.get("offline"))}
    if p.get("exit_px") is not None and p.get("days") is not None:
        again = side * (p["exit_px"] / entry - 1) - plans.COST[p["kind"]] - side * (p.get("fund_ann") or 0.0) * p["days"] / 365
        row["ret_again"] = again
        row["ret_ok"] = abs(again - p["ret"]) < 1e-9
    row["rule"] = rule_check(p, hist)
    return row


def classify(row: dict, state: str) -> tuple:
    """資料錯誤 > 執行落差 > 規則可能失效 > 正常波動, with the reason."""
    if row["rule"]["status"] == "不一致" or row.get("ret_ok") is False:
        return CLASS[0], row["rule"]["detail"] if row["rule"]["status"] == "不一致" else "報酬和計畫價格算不起來"
    if row["gap"]:
        return CLASS[0], "持有期間雷達離線，出場由事後補算"
    if row["late_h"] >= 1:
        return CLASS[1], f"晚 {row['late_h']:.0f} 小時才進場（計畫價 {plans.fmt(row['plan_px'])}，實際 {plans.fmt(row['entry'])}）"
    if row["why"] == "stop" and row["stop"] and row["exit_px"] and row["side"] * (row["exit_px"] - row["stop"]) / row["entry"] < -0.005:
        return CLASS[1], f"止損 {plans.fmt(row['stop'])} 被跳空穿過，成交在 {plans.fmt(row['exit_px'])}"
    if state in ("half", "paused") and row["ret"] < 0:
        return CLASS[2], f"這類訊號的實戰紀錄目前是「{learn.ZH[state]}」"
    return CLASS[3], "照規則進出，結果在研究的正常範圍內" if row["ret"] >= 0 or (row["R"] or 0) > BIG_LOSS_R else "照規則進出；虧損較大但仍是規則內的結果"


def kinds(book: dict, until: datetime) -> tuple:
    """Each kind's record as the rules judge it (live and its own shadow trades) and as actually traded, beside the
    research; each filter's rejects beside the grade they protect. Cumulative up to `until` (a day reviewed late shows
    the record as it stood that evening)."""
    tr, ex = [t for t in plans.learn_trades(book) if t.closed <= until], plans.expect()
    ls = learn.fold(tr, ex, plans.VERSUS)
    rules = learn.RULES[ls["version"]]
    stat = lambda xs: {"n": len(xs), "win": sum(x > 0 for x in xs) / len(xs) if xs else None, "avg": sum(xs) / len(xs) if xs else None}  # noqa: E731
    out = {}
    for k in plans.EXPECT:
        mu, sd = ex[k]
        rec = [t.ret for t in tr if t.key == k and t.promoted is None and (t.reason in (None, learn.PAUSED) or t.reason in rules.own_shadow)]
        live = [t.ret for t in tr if t.key == k and t.reason is None and t.promoted is None]
        s = stat(rec)
        out[k] = {"name": _kind_name(k), "state": ls["kinds"][k], **s, "live": stat(live), "exp_avg": mu, "exp_win": plans.RECENT.get(k, (0, None))[1],
                  "band": [mu - 1.96 * sd / math.sqrt(s["n"]), mu + 1.96 * sd / math.sqrt(s["n"])] if s["n"] else None}
    filt = {}
    for x, k in plans.VERSUS.items():
        xs = [t.ret for t in tr if t.reason == x or t.promoted == x]
        if xs:
            filt[x] = {"name": plans.SHADOW.get(x, x), "versus": _kind_name(k), "exp_avg": ex[k][0], "promoted": ls["filters"].get(x, False), **stat(xs)}
    return out, filt, ls


def accounts(accts: list, a: datetime, b: datetime) -> list:
    """Each paper account at the window's end: equity, the window's change, since inception, below its high, fills."""
    out = []
    for aid, name, st in accts:
        if not st:
            continue
        marks = [m for m in st.get("marks", []) if (_t(m["t"]) or b) <= b]
        if not marks:
            continue
        before = [m for m in marks if (_t(m["t"]) or b) <= a]
        eq, eq0 = marks[-1]["eq"], (before[-1]["eq"] if before else st["capital"])
        peak = max([st["capital"]] + [m["eq"] for m in marks])
        peak0 = max([st["capital"]] + [m["eq"] for m in before])
        fills = [f for f in st.get("fills", []) if _inside(f.get("t"), a, b)]
        legs = [f"{'買' if f['side'] == 'BUY' else '賣'} {(f.get('sym') or f.get('token') or st.get('symbol') or '').replace('_USDT_PERP', '').replace('_USDT', '')}" for f in fills]
        out.append({"id": aid, "name": name, "equity": eq, "day": eq / eq0 - 1 if eq0 else None, "total": eq / st["capital"] - 1,
                    "dd": eq / peak - 1, "dd0": eq0 / peak0 - 1, "fills": len(fills), "legs": legs[:8], "why": fills[-1].get("why") if fills else None})
    return out


def alerts_part(alerts: list, outcomes: list, a: datetime, b: datetime) -> dict:
    inw = [x for x in alerts if _inside(x.get("t"), a, b)]
    lv = {}
    for x in inw:
        lv[x["level"]] = lv.get(x["level"], 0) + 1
    ids = {x["id"] for x in inw if x.get("side")}
    hr = [o["r"] for o in outcomes if o.get("id") in ids and o.get("h") == 3600]
    return {"n": len(inw), "levels": lv, "critical": [x["title"] for x in inw if x["level"] == "critical" and x.get("kind") != "risk"][:5],
            "scored": len(hr), "hit_1h": sum(r > 0 for r in hr) / len(hr) if hr else None}


def growth(a: datetime, b: datetime, closes=None) -> dict:
    """New growth-report versions in the window, and versions whose 1/3/6/12-month mark fell in it (their return
    against SPY from the report's price): the record of how the scores do, kept, never used to change them. Each row
    names its scoring rules and method text, so a score defined one way is never pooled with one defined another."""
    new, matured = [], []
    rdir = chat.DIR / "report"
    files = sorted(rdir.glob("*.json")) if rdir.exists() else []
    for f in files:
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
            at = datetime.fromisoformat(v["at"])
        except (ValueError, KeyError, OSError):
            continue
        sc, dr = v.get("score") or {}, v.get("direction") or {}
        two = _two(v)
        if a < at <= b:
            new.append({"t": v["t"], "stamp": v.get("stamp"), "rules": v.get("rules"), "sha": (v.get("method") or {}).get("sha"), **two,
                        "coverage": sc.get("coverage"), "normalized": sc.get("normalized"),
                        "grade": sc.get("grade") or chat.GATE_ZH.get(sc.get("gate"), sc.get("gate")), "direction": dr.get("final"),
                        "p0": (v.get("facts") or {}).get("p0", {}).get("price")})
        for h in (1, 3, 6, 12):
            mark = at + pd.DateOffset(months=h)
            if a < mark <= b and closes:
                ret = _ret(closes, v["t"], at, mark)
                spy = _ret(closes, "SPY", at, mark)
                matured.append({"t": v["t"], "stamp": v.get("stamp"), "rules": v.get("rules"), "sha": (v.get("method") or {}).get("sha"), **two,
                                "months": h, "direction": dr.get("final"), "normalized": sc.get("normalized"),
                                "ret": ret, "spy": spy, "excess": ret - spy if ret is not None and spy is not None else None})
    return {"new": new, "matured": matured}


def _two(v: dict) -> dict:
    """The version's score with item 11 counted and without it (the shadow), and whether it counted."""
    if not isinstance((v.get("model") or {}).get("indicators"), dict):
        n = (v.get("score") or {}).get("normalized")
        return {"news_role": None, "with_news": n, "without_news": n}
    return {"news_role": chat.news_role(v), **chat.totals(v)}


FORWARD = (1, 3, 6, 12)  # months
FWD_MIN, FWD_MONTHS, FWD_LEVEL, FWD_DRAWS = 30, 6, 0.90, 2000  # research/news_item_design.md, written before any outcome existed


def _spearman(x: np.ndarray, y: np.ndarray) -> float:
    rx, ry = pd.Series(x).rank().to_numpy(), pd.Series(y).rank().to_numpy()  # ties share the average rank
    return float(np.corrcoef(rx, ry)[0, 1]) if rx.std() > 0 and ry.std() > 0 else 0.0


def news_forward(closes, now: datetime) -> dict:
    """The pre-written forward rule for item 11: for reports of rules 4 on, Spearman of the score with item 11 and
    without it against the return over SPY at 1/3/6/12 months; the difference gets a 90% interval by resampling report
    months. It decides only once 30 reports from 6 months have matured at 3 months."""
    rows = []
    rdir = chat.DIR / "report"
    for f in sorted(rdir.glob("*.json")) if rdir.exists() else []:
        try:
            v = json.loads(f.read_text(encoding="utf-8"))
            at = datetime.fromisoformat(v["at"])
        except (ValueError, KeyError, OSError):
            continue
        if (v.get("rules") or 0) < 4 or not closes:
            continue
        two = _two(v)
        for h in FORWARD:
            mark = at + pd.DateOffset(months=h)
            if mark <= now and two["with_news"] is not None and two["without_news"] is not None:
                ret, spy = _ret(closes, v["t"], at, mark), _ret(closes, "SPY", at, mark)
                if ret is not None and spy is not None:
                    rows.append((h, at.strftime("%Y-%m"), two["with_news"], two["without_news"], ret - spy))
    out, rng = {}, np.random.default_rng(11)
    for h in FORWARD:
        r = [x for x in rows if x[0] == h]
        months = sorted({x[1] for x in r})
        cell = {"n": len(r), "months": len(months)}
        if len(r) >= FWD_MIN and len(months) >= FWD_MONTHS:
            w, wo, ex = (np.array([x[i] for x in r]) for i in (2, 3, 4))
            cell["diff"] = _spearman(w, ex) - _spearman(wo, ex)
            by = {m: [i for i, x in enumerate(r) if x[1] == m] for m in months}
            draws = []
            for _ in range(FWD_DRAWS):
                idx = np.concatenate([by[m] for m in rng.choice(months, len(months))])
                draws.append(_spearman(w[idx], ex[idx]) - _spearman(wo[idx], ex[idx]))
            cell["lo"], cell["hi"] = (float(np.quantile(draws, q)) for q in ((1 - FWD_LEVEL) / 2, (1 + FWD_LEVEL) / 2))
        out[str(h)] = cell  # string keys: the record goes through JSON and comes back with strings
    m3, m6 = out["3"], out["6"]
    scored = chat.NEWS_IN_TOTAL
    if "lo" not in m3:
        action = "累積中"
    elif m3["lo"] > 0 and m6.get("diff", 0) > 0 and not scored:
        action = "提議納入總分"
    elif m3["hi"] < 0 and scored:
        action = "改為參考欄位"
    else:
        action = "維持"
    return {"role": "scored" if scored else "reference", "action": action, "horizons": out, "need": {"n": FWD_MIN, "months": FWD_MONTHS}}


def _ret(closes, t: str, a: datetime, b: datetime) -> float | None:
    try:
        c = closes(t)
        c0, c1 = c[c.index <= pd.Timestamp(a.date())], c[c.index <= pd.Timestamp(b.date())]
        return float(c1.iloc[-1] / c0.iloc[-1] - 1) if len(c0) and len(c1) else None
    except Exception:  # a missing price is a gap in the record, never a failed review
        return None


def _downtime(a: float, b: float) -> float:
    try:
        rows = [json.loads(x) for x in DOWN.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (FileNotFoundError, ValueError):
        return 0.0
    return sum(max(0.0, min(r["to"], b) - max(r["from"], a)) for r in rows)


def _outcomes() -> list:
    try:
        return [json.loads(x) for x in OUTCOMES.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (FileNotFoundError, ValueError):
        return []


def build(d: date, book: dict, accts: list = (), alerts: list = (), outcomes: list | None = None, downtime=None, history=None,
          closes=None, marks: dict | None = None, now: datetime | None = None) -> dict:
    """Day d's review from the raw records. history(sym) -> the rules' replayed trades for that market (or None);
    closes(ticker) -> daily closes (for the growth reports' outcomes); marks {sym: price}: the open plans' prices right
    now, shown only on a review built within a day of its close (a catch-up of an older day has no such prices)."""
    a, b = window(d)
    downtime = downtime or _downtime
    ks, filt, ls = kinds(book, b)
    state = {k: v["state"] for k, v in ks.items()}
    closed = []
    for p in book.get("closed", []):
        if _inside(p.get("closed"), a, b) and p.get("ret") is not None:
            row = trade(p, history(p["sym"]) if history and p["kind"] in ("trend", "cdip", "rsi2") else None)
            row["class"], row["class_why"] = classify(row, state.get(row["key"], "full"))
            closed.append(row)
    opened = [{"sym": p["sym"], "name": p.get("name") or p["sym"], "kind": _kind_name(plans.key(p)) if plans.key(p) in plans.EXPECT else p["kind"],
               "side": p["side"], "entry": p["entry"], "stop": p.get("stop"), "risk_usd": p.get("risk_usd"), "late_h": p.get("late") or 0.0,
               "live_cut": bool(p.get("live_cut")), "promoted": p.get("promoted"), "pending": bool(p.get("pending"))}
              for p in [*book.get("open", {}).values(), *book.get("closed", [])] if _inside(p.get("t"), a, b)]
    cancelled = [{"sym": p["sym"], "name": p.get("name") or p["sym"]} for p in book.get("unfilled", []) if _inside(p.get("closed"), a, b)]
    shadow = [p for p in book.get("shadow_closed", []) if _inside(p.get("closed"), a, b) and p.get("ret") is not None]
    events = [e for e in ls["events"] if a < datetime.fromisoformat(e["t"]) <= b]
    acc = accounts(list(accts), a, b)
    al = alerts_part(list(alerts), _outcomes() if outcomes is None else outcomes, a, b)
    gr = growth(a, b, closes)
    if closes:
        gr["forward"] = news_forward(closes, b)
    off = downtime(a.timestamp(), b.timestamp()) / 60
    major = [f"{'暫停' if e['to'] == 'paused' else learn.ZH.get(e['to'], e['to'])}：{ks[e['name']]['name'] if e['scope'] == 'kind' else plans.SHADOW.get(e['name'], e['name'])}"
             for e in events if e["rule"] in ("pause", "restore", "promote", "demote")]
    major += [f"{r['name']} 虧損 {r['R']:.1f}R" for r in closed if r["R"] is not None and r["R"] <= BIG_LOSS_R]
    major += [f"{r['name']} 資料或系統問題：{r['class_why']}" for r in closed if r["class"] == CLASS[0]]
    major += [f"{x['name']} 距高點 {x['dd']:.1%}，跌破 -{math.floor(-x['dd'] / DD_STEP) * DD_STEP:.0%}" for x in acc
              if math.floor(-x["dd"] / DD_STEP) > math.floor(-x["dd0"] / DD_STEP) and x["dd"] <= -DD_STEP]
    # downtime is major only when it cost a signal: stops and limits during a gap are rebuilt from candles, and a signal found
    # late is still sent while the research says it is worth taking; one found later than that is the real loss
    stale = [p for p in [*book.get("shadow", {}).values(), *book.get("shadow_closed", [])] if p.get("shadow") == "stale" and _inside(p.get("t"), a, b)]
    if stale:
        major.append(f"太晚才偵測到、沒有通知的訊號 {len(stale)} 個：{'、'.join(p.get('name') or p['sym'] for p in stale[:5])}"
                     + (f"（雷達離線 {off:.0f} 分鐘）" if off >= 1 else ""))
    major += al["critical"]
    fw = (gr.get("forward") or {}).get("action")
    if fw in ("提議納入總分", "改為參考欄位"):
        major.append(f"成長股第 11 項前進檢驗：{fw}")
    live = bool(closed or opened or cancelled or events or any(x["fills"] for x in acc) or gr["matured"] or major)
    empty = not (live or shadow or gr["new"] or al["n"])
    rec = {"v": V, "date": d.isoformat(), "window": [a.isoformat(), b.isoformat()], "made": (now or datetime.now().astimezone()).isoformat(timespec="seconds"),
           "rules": ls["version"], "empty": empty, "push": live, "label": LABEL}
    if empty:
        return rec
    rets = [r["ret"] for r in closed]
    fresh = marks and (now or datetime.now().astimezone()) - b < timedelta(hours=24)
    rec["open_now"] = [{"name": p.get("name") or p["sym"], "side": p["side"], "kind": _kind_name(plans.key(p)) if plans.key(p) in plans.EXPECT else p["kind"],
                        "move": p["side"] * (marks[p["sym"]] / p["entry"] - 1)} for p in book.get("open", {}).values()
                       if fresh and not p.get("pending") and marks.get(p["sym"])]
    rec.update(closed=closed, opened=opened, cancelled=cancelled,
               shadow={"n": len(shadow), "avg": sum(p["ret"] for p in shadow) / len(shadow) if shadow else None},
               day={"n": len(rets), "wins": sum(r > 0 for r in rets), "avg": sum(rets) / len(rets) if rets else None,
                    "R": sum(r["R"] for r in closed if r["R"] is not None) if closed else None},
               kinds=ks, filters=filt, learn={"version": ls["version"], "note": learn.RULES[ls["version"]].note, "states": ls["kinds"],
                                              "filters": ls["filters"], "events": events},
               accounts=acc, alerts=al, growth=gr, data={"downtime_min": round(off, 1), "gaps": [r["name"] for r in closed if r["gap"]]}, major=major)
    return rec


def text(rec: dict) -> list:
    """The record as short lines: the page's summary, the notification and Claude's only material."""
    if rec.get("empty"):
        return [f"{rec['date']}：今天沒有策略事件。"]
    pct = lambda x: "—" if x is None else f"{x:+.2%}"  # noqa: E731
    out = [f"復盤日期 {rec['date']}（{rec['window'][0][5:16].replace('T', ' ')} 到 {rec['window'][1][5:16].replace('T', ' ')}）"]
    dd = rec["day"]
    if dd["n"]:
        out.append(f"今天平倉 {dd['n']} 筆，賺錢 {dd['wins']} 筆，平均每筆 {pct(dd['avg'])}" + (f"，合計 {dd['R']:+.2f}R" if dd["R"] is not None else ""))
        for r in rec["closed"]:
            rr = f"（{r['R']:+.2f}R）" if r["R"] is not None else ""
            out.append(f"- {r['name']} {r['kind']}：{pct(r['ret'])}{rr}，{WHY.get(r['why'], r['why'])}，歸類「{r['class']}」：{r['class_why']}"
                       f"；規則重放：{r['rule']['status']}")
    else:
        out.append("今天沒有平倉。")
    if rec["opened"]:
        out.append(f"今天開倉 {len(rec['opened'])} 筆：" + "、".join(f"{o['name']}（{o['kind']}）" for o in rec["opened"]))
    if rec.get("open_now"):
        out.append("進行中的計畫：" + "、".join(f"{o['name']} {'多' if o['side'] > 0 else '空'} {pct(o['move'])}" for o in rec["open_now"]))
    if rec["cancelled"]:
        out.append(f"掛單沒成交而取消 {len(rec['cancelled'])} 筆：" + "、".join(o["name"] for o in rec["cancelled"]))
    if rec["shadow"]["n"]:
        out.append(f"只在背景追蹤的訊號今天結束 {rec['shadow']['n']} 筆，平均 {pct(rec['shadow']['avg'])}")
    for e in rec["learn"]["events"]:
        out.append(f"學習規則：{e['why']}")
    ks = [k for k in rec["kinds"].values() if k["n"]]
    if ks:
        out.append("各策略累計（實戰對研究預期）：")
        for k in ks:
            judged = f"目前「{learn.ZH[k['state']]}」" if k["n"] >= learn.RULES[rec["rules"]].half_n else f"未滿 {learn.RULES[rec['rules']].half_n} 筆，還不判斷"
            out.append(f"- {k['name']}：{k['n']} 筆，勝率 {k['win']:.0%}，平均 {pct(k['avg'])}；研究預期平均 {pct(k['exp_avg'])}"
                       + (f"、勝率 {k['exp_win']:.0%}" if k["exp_win"] is not None else "") + f"；{judged}")
    for x in rec["accounts"]:
        out.append(f"- 模擬帳戶 {x['name']}：淨值 {x['equity']:,.0f}，今天 {pct(x['day'])}，累計 {pct(x['total'])}，距高點 {x['dd']:.1%}"
                   + (f"，成交 {x['fills']} 筆" if x["fills"] else ""))
    al = rec["alerts"]
    if al["n"]:
        out.append(f"警報 {al['n']} 則" + (f"；有方向的警報 1 小時後對了 {al['hit_1h']:.0%}（{al['scored']} 則）" if al["hit_1h"] is not None else ""))
    for g in rec["growth"]["new"]:
        out.append(f"成長股報告 {g['t']}（規則第 {g.get('rules') or '?'} 版）：標準化 {g['normalized']}、{g['grade']}、研究方向 {g['direction']}")
    if fw := rec["growth"].get("forward"):
        m3 = fw["horizons"]["3"]
        out.append(f"成長股第 11 項（{'參考，不計分' if fw['role'] == 'reference' else '計分'}）前進檢驗：3 個月已成熟 {m3['n']} 份、{m3['months']} 個月"
                   f"（需要 {fw['need']['n']} 份、{fw['need']['months']} 個月）；{fw['action']}")
    for g in rec["growth"]["matured"]:
        out.append(f"成長股報告 {g['t']}（規則第 {g.get('rules') or '?'} 版）滿 {g['months']} 個月：報酬 {pct(g['ret'])}，SPY {pct(g['spy'])}，超額 {pct(g['excess'])}")
    if rec["data"]["downtime_min"] >= 1:
        out.append(f"雷達離線 {rec['data']['downtime_min']:.0f} 分鐘")
    if rec["major"]:
        out.append("重大事件：" + "；".join(rec["major"]))
    return out


SYSTEM = "\n".join((
    "你是 Ora Probata 的每日復盤助理。標準輸入是程式整理好的今日復盤（模擬紀錄，不是真實下單）。",
    "用繁體中文寫 120 到 220 字：先說今天最值得注意的一件事，再說各策略和研究預期比起來怎麼樣，最後一句說接下來要留意什麼。",
    "數字只能照抄標準輸入裡出現過的，不要自己計算新數字，也不要加入資料以外的市場消息。",
    "不給買賣或下單建議，不加免責聲明（頁面上已經有）。短句，一句一個重點。",
))


def check_numbers(words: str, material: str) -> list:
    """Numbers in Claude's paragraph that the material does not contain (as values: 1.20 equals 1.2)."""
    val = lambda s: float(s.replace(",", ""))  # noqa: E731
    have = {round(val(x), 6) for x in NUM.findall(material)}
    return [x for x in NUM.findall(words) if round(val(x), 6) not in have]


def narrate(rec: dict) -> dict:
    """Claude's paragraph from the record's own lines (no tools, no session); hidden when a number does not check."""
    if why := chat._over_budget():
        return {"status": "skipped", "why": why, "text": ""}
    if not chat.claude_bin():
        return {"status": "skipped", "why": "這台電腦找不到 Claude Code", "text": ""}
    material = "\n".join(text(rec))
    args = [chat.claude_bin(), "-p", "根據標準輸入的復盤數據寫今天的復盤說明。", "--output-format", "json", "--no-session-persistence",
            *chat._isolated(""), "--append-system-prompt", SYSTEM]
    if os.environ.get("QD_CHAT_MODEL"):
        args += ["--model", os.environ["QD_CHAT_MODEL"]]
    chat.WORK.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(args, input=material, capture_output=True, text=True, encoding="utf-8", cwd=chat.WORK, env=chat.clean_env(),
                           timeout=NARRATE_TIMEOUT)
        d = json.loads(r.stdout)
    except subprocess.TimeoutExpired:
        return {"status": "failed", "why": "Claude 回覆超過時間", "text": ""}
    except ValueError:
        return {"status": "failed", "why": chat._failure(None, r.stderr or "", r.returncode), "text": ""}
    if d.get("is_error") or d.get("subtype") != "success":
        return {"status": "failed", "why": chat._failure(d, r.stderr or "", r.returncode), "text": ""}
    words = (d.get("result") or "").strip()
    bad = check_numbers(words, material)
    if bad:
        return {"status": "numbers", "why": f"說明裡有資料沒有的數字（{'、'.join(bad[:5])}），已隱藏", "text": "", "rejected": words}
    return {"status": "ok", "text": words, "cost_usd": d.get("total_cost_usd")}


def _words(narrator, rec: dict) -> dict:
    """The paragraph, or a failure: a crash must still let the day be saved, or every scan would rebuild it and ask
    Claude again."""
    try:
        return narrator(rec)
    except Exception as e:
        return {"status": "failed", "why": f"說明產生時出錯：{str(e)[:120]}", "text": ""}


def write(rec: dict):
    DIR.mkdir(parents=True, exist_ok=True)
    p = path(date.fromisoformat(rec["date"]))
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def ensure(now: datetime, sources, narrator=narrate) -> list:
    """Build every review that is due (idempotent: a day with a file is never built again) and try again a recent
    paragraph that failed. sources() -> the build() keyword arguments, read once. Returns the records built, oldest
    first; a paragraph written on a later try is saved quietly (the day's notification already went out)."""
    days, out = due(now), []
    at = now.isoformat(timespec="seconds")
    if days:
        src = sources()
        recent = now.astimezone().date() - timedelta(days=NARRATE_DAYS)
        for d in days:
            rec = build(d, now=now, **src)
            if not rec["empty"]:
                rec["narrative"] = {**_words(narrator, rec), "tries": 1, "at": at} if d >= recent else {"status": "late", "why": "補做的舊復盤，不請 Claude 寫說明", "text": ""}
            write(rec)
            out.append(rec)
    for d in redo(now):
        rec = load(d.isoformat())
        rec["narrative"] = {**_words(narrator, rec), "tries": rec["narrative"].get("tries", 1) + 1, "at": at}
        write(rec)
    return out


def notice(rec: dict) -> tuple:
    """(title, body) for Mac and ntfy: the day's essentials, then Claude's paragraph when it passed the number check."""
    lines = text(rec)
    head = [x for x in lines[1:] if not x.startswith("- ") and not x.endswith("：")][:3]  # not a list's heading without its items
    words = (rec.get("narrative") or {}).get("text") or ""
    body = "\n".join(head) + (f"\n{words[:260]}" if words else "")
    return f"每日復盤 {rec['date'][5:].replace('-', '/')}", body


def index(limit: int = 60) -> list:
    """Every review with something in it, newest first, as a short summary for the page's list."""
    out = []
    for p in sorted(DIR.glob("*.json"), reverse=True)[:limit * 3]:
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if r.get("empty"):
            continue
        out.append({"date": r["date"], "closed": r["day"]["n"], "wins": r["day"]["wins"], "R": r["day"]["R"], "opened": len(r["opened"]),
                    "events": len(r["learn"]["events"]), "major": len(r["major"])})
        if len(out) >= limit:
            break
    return out


def load(d: str) -> dict | None:
    try:
        return json.loads(path(date.fromisoformat(d)).read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
