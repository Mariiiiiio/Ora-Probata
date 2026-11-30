"""Per-stock fundamentals for the 個股分析 page and its chat: the last quarters of Yahoo's statements with quarter-on-
quarter and year-on-year changes, margins, cash flow, flags for one-off and non-operating items, earnings surprises with
how the stock reacted, analyst estimates and their revisions, recent rating changes, valuation and headlines.

Cached per stock per day; a failed fetch is not cached (tried again after ten minutes). Raw Yahoo figures can mislead
(a non-cash mark-to-market turns a profitable company's net margin to -176%, investment gains halve a P/E), so the
flags point out where the reported numbers differ from the operating business.

US filers also get SEC EDGAR's XBRL companyfacts: Yahoo has five quarters, while revenue acceleration needs six and
eight quarters of YoY need twelve. SEC quarters overlay Yahoo's rows and extend the history; foreign filers (20-F/6-K)
and an unreachable SEC stay on Yahoo. This module owns every number the growth report uses: the cell table, the
report's data sheet and the valuation math."""
import gzip
import json
import math
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal, Mapping, TypedDict
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

ET = ZoneInfo("America/New_York")
_CACHE: dict = {}  # ticker -> (day, data)
_FAIL: dict = {}  # ticker -> time of the last failed fetch
_LOCK = threading.Lock()

INCOME = {"revenue": ["Total Revenue", "Operating Revenue"], "gross": ["Gross Profit"], "op": ["Operating Income"],
          "pretax": ["Pretax Income"], "ni": ["Net Income", "Net Income Common Stockholders"], "eps": ["Diluted EPS", "Basic EPS"],
          "unusual": ["Total Unusual Items", "Total Unusual Items Excluding Goodwill"], "rd": ["Research And Development"]}
CASH = {"ocf": ["Operating Cash Flow"], "capex": ["Capital Expenditure"], "fcf": ["Free Cash Flow"], "sbc": ["Stock Based Compensation"],
        "buyback": ["Repurchase Of Capital Stock"]}
BAL = {"cash": ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"], "debt": ["Total Debt"],
       "inventory": ["Inventory"], "equity": ["Stockholders Equity"]}


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _row(df: pd.DataFrame, names: list, col) -> float | None:
    for n in names:
        if df is not None and n in df.index and col in df.columns:
            return _num(df.at[n, col])
    return None


def _ratio(a, b):
    return a / b if a is not None and b not in (None, 0) else None


def _chg(a, b):
    return a / b - 1 if a is not None and b not in (None, 0) and b > 0 else None


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


# ---------------------------------------------------------------------------------------------- SEC EDGAR
SEC_DIR = Path(__file__).parent.parent / "data" / "sec"  # cik.json, and one companyfacts copy per CIK per day
SEC_UA = "QuantDesk personal research tool"  # QD_SEC_UA overrides it per request; never an email address
SEC_GAP = 0.15  # seconds between two SEC requests: the SEC asks for at most ten per second
SEC_TIMEOUT = 8  # a slow SEC never holds the 財報 tab: that fetch goes Yahoo-only and retries in ten minutes
SEC_US = re.compile(r"[A-Z]{1,5}(-[A-Z])?")  # 2330.TW, ^GSPC and BTC-USD never ask the SEC
QKEEP = 12  # merged quarters kept: eight shown, plus the bases of their YoY and the newest one's acceleration
MISMATCH = 0.02  # SEC and Yahoo revenue for the same quarter further apart than this: the mismatch trap
QDAYS = (77, 119)  # a fiscal quarter's length in days: 11 to 17 weeks, so Costco's 12- and 16-week quarters count, not only 13-week ones
NEAR = 31  # two dates this close name the same period (Yahoo dates Costco's quarter ended 2026-05-10 as 2026-05-31); quarters are
# at least 77 days apart, so no date is near two of them
_SEC_LOCK = threading.Lock()  # one SEC request at a time, spaced SEC_GAP apart; also guards cik.json
_SEC_LAST = [0.0]
_urlopen = urllib.request.urlopen  # a module name so tests can answer without the network

# us-gaap concepts per field, in priority order. The fallback is chosen PER PERIOD: filers switch concepts over time
# (SalesRevenueNet before ASC 606, RevenueFromContract... after), so each period takes the first concept that has it.
FLOW = {  # duration facts (start..end)
    # Revenues is us-gaap's total; the ASC 606 contract concept is only part of it for firms with interest or reserve
    # income (CRCL: 0.21B of 0.87B), so it comes second
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueGoodsNet"],
    "gross": ["GrossProfit"],
    "cost": ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"],  # gross = revenue − cost when untagged (GOOGL)
    "op": ["OperatingIncomeLoss"],
    "pretax": ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
               "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"],
    "ni": ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"],
    "eps": ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"],
    "rd": ["ResearchAndDevelopmentExpense"],
    "ocf": ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "sbc": ["ShareBasedCompensation", "AllocatedShareBasedCompensationExpense"],
    "buyback": ["PaymentsForRepurchaseOfCommonStock"],
    "dil_shares": ["WeightedAverageNumberOfDilutedSharesOutstanding"],
}
POINT = {  # instant facts at the period end
    "cash": ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"],
    "sti": ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent"],
    "debt_lt": ["LongTermDebt", "LongTermDebtNoncurrent"],  # LongTermDebt includes the current portion; Noncurrent does not
    "debt_cur": ["LongTermDebtCurrent", "DebtCurrent"],
    "debt_st": ["ShortTermBorrowings", "CommercialPaper"],
    "inventory": ["InventoryNet"],
    "equity": ["StockholdersEquity"],
    "rpo": ["RevenueRemainingPerformanceObligation"],
}
NEGATIVE = ("capex", "buyback")  # the SEC reports payments as positive; rows keep Yahoo's sign (an outflow is negative)


class SecUnavailable(Exception):
    """The SEC could not be reached or answered something unreadable: Yahoo only, retried in ten minutes."""


@dataclass(frozen=True)
class SecPoint:
    """One number for one period as FIRST published: the earliest-filed fact for that concept and period."""
    val: float
    filed: str
    form: str
    label: str | None  # 'FQ3 FY26' | 'FY26', only from the period's own filing (a comparative carries a later fy/fp)
    concept: str
    derived: str | None = None  # None = reported | 'FY−9M' | 'YTD差' | 'FY−三季' | '營收−成本' | ...
    restated: float | None = None  # the latest filing's value for the same period, when it differs by 0.5% or more


class SecData(TypedDict):
    cik: int
    currency: str  # revenue's unit; monetary facts in any other unit are ignored
    quarters: dict  # actual quarter end 'YYYY-MM-DD' -> {field: SecPoint}
    years: dict  # fiscal-year end -> {field: SecPoint}
    latest: tuple  # (form, filed) of the newest revenue filing: the sheet's 資料截止


def _sec_get(url: str, cache: Path | None = None) -> dict:
    """One SEC JSON document, or today's cached copy. Raises SecUnavailable."""
    if cache is not None and cache.is_file():
        try:
            return json.loads(cache.read_bytes())
        except ValueError:
            pass
    with _SEC_LOCK:
        time.sleep(max(0.0, SEC_GAP - (time.monotonic() - _SEC_LAST[0])))
        req = urllib.request.Request(url, headers={"User-Agent": os.environ.get("QD_SEC_UA") or SEC_UA, "Accept-Encoding": "gzip"})
        try:
            with _urlopen(req, timeout=SEC_TIMEOUT) as r:
                body = r.read()
        except (OSError, ValueError) as e:  # URLError and HTTPError are OSErrors
            raise SecUnavailable(f"{e.__class__.__name__}") from e
        finally:
            _SEC_LAST[0] = time.monotonic()
    try:
        obj = json.loads(gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body)
    except (ValueError, OSError) as e:
        raise SecUnavailable("回應無法解讀") from e
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_name(cache.name + ".tmp")
        tmp.write_text(json.dumps(obj), encoding="utf-8")
        os.replace(tmp, cache)
        for old in cache.parent.glob(f"{cache.name.rsplit('-', 1)[0]}-*.json"):
            if old != cache:
                old.unlink(missing_ok=True)
    return obj


def _cik(t: str) -> int | None:
    """Ticker -> CIK through EDGAR's search index (company_tickers.json answers 403). data/sec/cik.json remembers a hit
    forever and a miss for the day."""
    path, day = SEC_DIR / "cik.json", date.today().isoformat()
    with _SEC_LOCK:
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
    hit = known.get(t)
    if isinstance(hit, int):
        return hit
    if hit == day:
        return None
    res = _sec_get(f"https://efts.sec.gov/LATEST/search-index?keysTyped={urllib.parse.quote(t)}")
    want, cik = t.replace(".", "-"), None
    for h in (res.get("hits") or {}).get("hits") or []:
        tk = (h.get("_source") or {}).get("tickers") or []
        if want in {x.strip().replace(".", "-") for x in (tk.split(",") if isinstance(tk, str) else tk)}:
            try:
                cik = int(h.get("_id"))
            except (TypeError, ValueError):
                continue
            break
    with _SEC_LOCK:
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            known = {}
        known[t] = cik if cik is not None else day
        path.parent.mkdir(parents=True, exist_ok=True)
        path.with_suffix(".tmp").write_text(json.dumps(known), encoding="utf-8")
        os.replace(path.with_suffix(".tmp"), path)
    return cik


def edgar(t: str) -> SecData | None:
    """The stock's SEC series, or None when it has no US quarterly XBRL (TSM files 20-F/6-K; non-US tickers).
    Raises SecUnavailable. QD_SEC=0 turns the SEC off."""
    if os.environ.get("QD_SEC") == "0" or not SEC_US.fullmatch(t):
        return None
    cik = _cik(t)
    if cik is None:
        return None
    raw = _sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json", SEC_DIR / f"CIK{cik:010d}-{date.today():%Y%m%d}.json")
    try:
        return sec_series(raw)
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        raise SecUnavailable("companyfacts 格式不符") from e


def _label(f: dict) -> str | None:
    fy, fp = f.get("fy"), f.get("fp")
    if not isinstance(fy, int) or fp not in ("Q1", "Q2", "Q3", "Q4", "FY") or _days(f["end"], f["filed"]) > 120:
        return None
    return f"FY{fy % 100:02d}" if fp == "FY" else f"F{fp} FY{fy % 100:02d}"


def _points(g: dict, concepts: list, unit: str, instant: bool) -> dict:
    """{(start, end) or end: SecPoint}: per period the first concept that has it, and within it the earliest filing."""
    out = {}
    for c in concepts:
        by = {}
        for f in ((g.get(c) or {}).get("units") or {}).get(unit) or []:
            if f.get("val") is None or not f.get("end") or not f.get("filed") or instant != ("start" not in f):
                continue
            by.setdefault(f["end"] if instant else (f["start"], f["end"]), []).append(f)
        for k, fs in by.items():
            if k in out:
                continue
            fs.sort(key=lambda f: f["filed"])
            a, z = fs[0], fs[-1]
            moved = z["val"] != a["val"] and abs(z["val"] - a["val"]) >= 0.005 * abs(a["val"])
            out[k] = SecPoint(float(a["val"]), a["filed"], a.get("form") or "", _label(a), c, None, float(z["val"]) if moved else None)
    return out


def _isq(a: str, b: str) -> bool:
    return QDAYS[0] <= _days(a, b) <= QDAYS[1]


def _quarterly(d: dict) -> dict:
    """{(start, end): point} -> {quarter end: point}. A direct 80–100-day fact wins; otherwise the difference of two
    year-to-date facts sharing a start (10-Q cash flow is YTD only), so Q4 = FY − 9M; else FY − (Q1+Q2+Q3). A quarter is
    QDAYS long."""
    q = {e: p for (s, e), p in d.items() if _isq(s, e)}
    by_start = {}
    for (s, e), p in d.items():
        by_start.setdefault(s, []).append((e, p))
    for s, xs in by_start.items():
        xs.sort(key=lambda x: x[0])
        for (ea, a), (eb, b) in zip(xs, xs[1:]):
            if eb in q or _days(s, ea) < QDAYS[0] or not _isq(ea, eb):
                continue
            fy = 350 <= _days(s, eb) <= 380
            q[eb] = SecPoint(b.val - a.val, b.filed, b.form, f"FQ4 {b.label}" if fy and b.label else None if fy else b.label,
                             b.concept, "FY−9M" if fy else "YTD差")
    for (s, e), p in d.items():
        if e in q or not 350 <= _days(s, e) <= 380:
            continue
        ks = [k for k in sorted(q) if s < k < e]
        if len(ks) == 3 and all(_isq(a, b) for a, b in zip([s, *ks], [*ks, e])):
            q[e] = SecPoint(p.val - sum(q[k].val for k in ks), p.filed, p.form, f"FQ4 {p.label}" if p.label else None, p.concept, "FY−三季")
    return q


def _period(flows: dict, inst: dict, end: str) -> dict:
    """One period's points under the row's field names: gross from revenue − cost when untagged, cash with short-term
    investments (Yahoo's first choice), debt as long-term (+ current when only the noncurrent part is tagged) + short."""
    pts = {f: v[end] for f, v in flows.items() if end in v}
    cost = pts.pop("cost", None)
    if "gross" not in pts and cost and "revenue" in pts:
        rv = pts["revenue"]
        pts["gross"] = SecPoint(rv.val - cost.val, max(rv.filed, cost.filed), rv.form, rv.label, f"{rv.concept}−{cost.concept}", "營收−成本")
    c, s = inst["cash"].get(end), inst["sti"].get(end)
    if c:
        pts["cash"] = replace(c, val=c.val + s.val, derived="現金＋短期投資") if s else c
    lt = inst["debt_lt"].get(end)
    parts = [p for p in (lt, inst["debt_cur"].get(end) if not lt or lt.concept == "LongTermDebtNoncurrent" else None, inst["debt_st"].get(end)) if p]
    if parts:
        pts["debt"] = replace(parts[0], val=sum(p.val for p in parts), derived="＋".join(p.concept for p in parts) if len(parts) > 1 else None)
    pts.update({f: inst[f][end] for f in ("inventory", "equity", "rpo") if end in inst[f]})
    return pts


def sec_series(cf: dict) -> SecData | None:
    """Pure: companyfacts JSON -> point-in-time quarters and fiscal years, or None with fewer than four quarters of
    us-gaap revenue (foreign filers). Periods come from each fact's start/end, never fy/fp."""
    g = (cf.get("facts") or {}).get("us-gaap") or {}
    units = Counter()
    for c in FLOW["revenue"]:
        for u, fs in ((g.get(c) or {}).get("units") or {}).items():
            if "/" not in u and u != "shares":
                units[u] += len(fs)
    if not units:
        return None
    cur = units.most_common(1)[0][0]
    unit = {"eps": f"{cur}/shares", "dil_shares": "shares"}
    dur = {f: _points(g, cs, unit.get(f, cur), False) for f, cs in FLOW.items()}
    for f in NEGATIVE:
        dur[f] = {k: replace(p, val=-p.val, restated=None if p.restated is None else -p.restated) for k, p in dur[f].items()}
    quarterly = {f: _quarterly(d) for f, d in dur.items()}
    quarterly["dil_shares"] = {e: p for e, p in quarterly["dil_shares"].items() if p.derived is None}  # an average never subtracts
    quarterly["eps"] = {e: replace(p, derived=f"{p.derived}（股數不同，近似）") if p.derived else p for e, p in quarterly["eps"].items()}
    yearly = {f: {e: p for (s, e), p in d.items() if 350 <= _days(s, e) <= 380} for f, d in dur.items()}
    inst = {f: _points(g, cs, cur, True) for f, cs in POINT.items()}
    qs = {e: _period(quarterly, inst, e) for e in quarterly["revenue"]}
    if len(qs) < 4:
        return None
    filings = [(f["filed"], f.get("form") or "") for c in FLOW["revenue"] for f in ((g.get(c) or {}).get("units") or {}).get(cur) or [] if f.get("filed")]
    filed, form = max(filings)
    return {"cik": int(cf.get("cik") or 0), "currency": cur, "quarters": qs,
            "years": {e: _period(yearly, inst, e) for e in yearly["revenue"]}, "latest": (form, filed)}


# ---------------------------------------------------------------------------------------------- quarter rows
ROW_KEYS = (*INCOME, *CASH, *BAL)


def _yahoo_rows(inc, cf, bal) -> list:
    """Yahoo's statements as rows, newest first, before margins and changes."""
    if inc is None or inc.empty:
        return []
    cols = sorted(inc.columns, reverse=True)
    near = lambda df, c: min(df.columns, key=lambda x: abs((x - c).days)) if df is not None and not df.empty else None  # noqa: E731
    rows = []
    for c in cols:
        r = {"end": c.date().isoformat()}
        r.update({k: _row(inc, v, c) for k, v in INCOME.items()})
        cc, bc = near(cf, c), near(bal, c)  # statements are dated the same quarter end, give or take a few days
        r.update({k: _row(cf, v, cc) if cc is not None and abs((cc - c).days) < 20 else None for k, v in CASH.items()})
        r.update({k: _row(bal, v, bc) if bc is not None and abs((bc - c).days) < 20 else None for k, v in BAL.items()})
        if r["revenue"] is not None:
            rows.append({**r, "src": "Yahoo"})
    return rows


def _merge(rows: list, periods: dict | None) -> list:
    """SEC periods overlay the Yahoo row within NEAR days (SEC 2026-05-28 = Yahoo 2026-05-31) and take its date and values;
    Yahoo-only fields (unusual) stay; SEC periods without a Yahoo row extend the history. A quarter announced before its
    10-Q stays a Yahoo row."""
    if not periods:
        return rows
    rows = [dict(r) for r in rows]
    for end, pts in periods.items():
        rv = pts.get("revenue")
        if rv is None:
            continue
        r = next((y for y in rows if y["src"] == "Yahoo" and abs(_days(y["end"], end)) <= NEAR), None)
        if r is None:
            r = dict.fromkeys(ROW_KEYS)
            rows.append(r)
        elif r.get("revenue") and abs(rv.val / r["revenue"] - 1) > MISMATCH:
            r["rev_mismatch"] = r["revenue"]  # Yahoo's figure, kept so a wrong SEC concept shows up as a trap instead of passing silently
        if "ocf" in pts or "capex" in pts:
            r["fcf"] = None  # recomputed from the SEC's own cash flow lines
        r.update({k: p.val for k, p in pts.items()})
        r.update(end=end, src="SEC", filed=rv.filed, form=rv.form, label=rv.label,
                 derived={k: p.derived for k, p in pts.items() if p.derived}, restated={k: p.restated for k, p in pts.items() if p.restated is not None})
    return sorted(rows, key=lambda r: r["end"], reverse=True)


def _changes(rows: list) -> None:
    """In place: margins, FCF, changes against the quarter before (91 ± 28 days: 12- to 17-week quarters) and a year before (364 ± 28 days),
    matched BY DATE so a gap gives None instead of a wrong base; acceleration; cash quality; the per-row trap marks."""
    for r in rows:
        r["gm"], r["om"], r["nm"] = _ratio(r["gross"], r["revenue"]), _ratio(r["op"], r["revenue"]), _ratio(r["ni"], r["revenue"])
        if r["fcf"] is None and r["ocf"] is not None and r["capex"] is not None:
            r["fcf"] = r["ocf"] + r["capex"]  # Yahoo books capex as a negative number
        r["fcf_m"] = _ratio(r["fcf"], r["revenue"])
    back = lambda r, n: next((x for x in rows if abs(_days(x["end"], r["end"]) - n) <= 28), {})  # noqa: E731
    links = [(r, back(r, 91), back(r, 364)) for r in rows]
    for r, prev, ago in links:
        for k in ("revenue", "op", "ni", "eps", "fcf"):
            r[f"{k}_qoq"], r[f"{k}_yoy"] = _chg(r.get(k), prev.get(k)), _chg(r.get(k), ago.get(k))
        for k in ("gm", "om", "nm"):
            r[f"{k}_dq"] = r[k] - prev[k] if r.get(k) is not None and prev.get(k) is not None else None
            r[f"{k}_dy"] = r[k] - ago[k] if r.get(k) is not None and ago.get(k) is not None else None
        r["inv_qoq"] = _chg(r.get("inventory"), prev.get("inventory"))
        ni, op = r.get("ni"), r.get("op")
        r["cfo_ni"] = _ratio(r.get("ocf"), ni) if ni is not None and ni > 0 else None
        r["sbc_m"] = _ratio(r.get("sbc"), r["revenue"])
        r["nonop"] = op is not None and op > 0 and ni is not None and ni > 1.15 * op
        r["noncash"] = ni is not None and ni < 0 and op is not None and op > 0
        sbc = r.get("sbc")
        r["sbc_loss"] = op is not None and op < 0 and sbc is not None and op + sbc > 0  # stock pay, not the business, made the loss (CRCL's IPO quarter)
        r["oneoff"] = bool(r.get("unusual") and r.get("pretax") and abs(r["unusual"]) >= 0.1 * abs(r["pretax"]))
    for r, prev, _ in links:
        r["revenue_acc"] = r["revenue_yoy"] - prev["revenue_yoy"] if r["revenue_yoy"] is not None and prev.get("revenue_yoy") is not None else None


def quarters(inc: pd.DataFrame, cf: pd.DataFrame, bal: pd.DataFrame, sec: SecData | None = None) -> list:
    """Newest first: every line item we use, margins, and changes against the quarter before and a year before.
    With `sec`, the SEC's quarters overlay and extend Yahoo's (QKEEP kept)."""
    rows = _merge(_yahoo_rows(inc, cf, bal), sec and sec["quarters"])
    _changes(rows)
    return rows[:QKEEP] if sec else rows


def annual(inc: pd.DataFrame | None, cf: pd.DataFrame | None, bal: pd.DataFrame | None, sec: SecData | None = None) -> list:
    """Fiscal years newest first (five), the same keys as a quarter row: the 10-K facts, else Yahoo's annual statements."""
    rows = _merge(_yahoo_rows(inc, cf, bal), sec and sec["years"])
    _changes(rows)
    return rows[:5]


def ttm(q: list) -> dict | None:
    """The newest four quarters when consecutive: flows summed; margins and CFO/NI from the summed numerator and
    denominator, never an average of quarterly ratios."""
    x = q[:4]
    if len(x) < 4 or any(r.get("revenue") is None for r in x) or not all(_isq(b["end"], a["end"]) for a, b in zip(x, x[1:])):
        return None
    s = lambda k: sum(r[k] for r in x) if all(r.get(k) is not None for r in x) else None  # noqa: E731
    t = {k: s(k) for k in ("revenue", "gross", "op", "ni", "eps", "ocf", "capex", "fcf", "sbc")}
    t.update(end=x[0]["end"], start=x[-1]["end"], src="SEC" if all(r["src"] == "SEC" for r in x) else "Yahoo", filed=x[0].get("filed"),
             gm=_ratio(t["gross"], t["revenue"]), om=_ratio(t["op"], t["revenue"]), fcf_m=_ratio(t["fcf"], t["revenue"]),
             sbc_m=_ratio(t["sbc"], t["revenue"]), cfo_ni=_ratio(t["ocf"], t["ni"]) if t["ni"] is not None and t["ni"] > 0 else None)
    return t


def cagr(first: float | None, last: float | None, n: int) -> float | None:
    """(last/first)^(1/n) − 1 over n intervals (three yearly observations are two); None unless both are positive."""
    return (last / first) ** (1 / n) - 1 if first and last and first > 0 and last > 0 and n > 0 else None


SHOWN = 8  # quarters the page, the report and the 8-quarter trap summaries look at
EPS_BASIS = 0.01  # Yahoo's actual EPS (usually adjusted) this far from GAAP diluted EPS reads as another basis: beat
# statistics then compare adjusted with adjusted, quality work uses GAAP. 1% sits above the FY−9M derivation error (MU: 0.2%
# against its press release, research/r40_out) and below MU's real gap (1.7%), which 5% missed.
EPS_CENTS = 0.02  # ...and more than two cents apart, so cent rounding on a small EPS (0.10 against 0.11) never fires it
TRAPS = ("noncash", "sbc_loss", "nonop", "unusual", "oneoff", "eps_basis", "currency", "ttm_eps", "restated", "yahoo_only", "mismatch")  # the report's 陷阱
MARKS = (  # (row mark = flag code, what the 8-quarter summary says)
    ("nonop", "淨利明顯高於營業利益（業外收益）"),
    ("oneoff", "含一次性項目（達稅前盈餘 10% 以上）"),
    ("noncash", "本業賺錢但帳面淨利為負（多半是非現金或一次性項目）"),
    ("sbc_loss", "營業虧損主要來自股權薪酬（非現金，但會稀釋股東）"),
)


def flags(q: list, val: dict, est: dict, surprises: list, d: dict | None = None) -> list:
    """Plain-language notes on what changed and where the reported numbers differ from the operating business.
    Each has a `code`; the TRAPS codes go into the growth report. d: {"fin_currency", "currency", "sec"}."""
    if not q:
        return []
    x, out = q[0], []
    big = lambda v: f"{v / 1e9:,.1f}B" if abs(v) >= 1e9 else f"{v / 1e6:,.0f}M"  # noqa: E731
    add = lambda code, kind, text: out.append({"kind": kind, "text": text, "code": code})  # noqa: E731
    up = 0
    for i in range(len(q) - 1):
        if q[i]["revenue_qoq"] is not None and q[i]["revenue_qoq"] > 0:
            up += 1
        else:
            break
    if up >= 2:
        add("growth", "good", f"營收連續 {up} 季比上季成長")
    elif x.get("revenue_qoq") is not None and x["revenue_qoq"] < 0:
        add("growth", "warn", f"營收比上季 {x['revenue_qoq']:+.1%}")
    for k, nm in (("gm", "毛利率"), ("om", "營業利益率")):
        dq = x.get(f"{k}_dq")
        if dq is not None and abs(dq) >= 0.01:
            add("margins", "good" if dq > 0 else "warn", f"{nm}比上季 {dq * 100:+.1f} 個百分點（{x[k] - dq:.1%} → {x[k]:.1%}）")
    if x["nonop"]:
        add("nonop", "info", f"淨利 {big(x['ni'])} 高於營業利益 {big(x['op'])}：含業外收益（投資評價、利息等），看本業要看營業利益")
    if x["oneoff"]:
        add("unusual", "info", f"本季含一次性項目 {big(x['unusual'])}（約稅前盈餘的 {abs(x['unusual'] / x['pretax']):.0%}）")
    if x["noncash"]:
        add("noncash", "info", "本業賺錢但帳面淨利為負：多半是非現金或一次性項目，要看營業利益與現金流")
    if x["sbc_loss"]:
        add("sbc_loss", "info", f"營業虧損 {big(x['op'])}，其中股權薪酬 {big(x['sbc'])}（非現金，但會稀釋股東）：扣除後本業為正，要看現金流與股數")
    if x.get("fcf") is not None and x["fcf"] < 0:
        capex = f"（資本支出 {big(-x['capex'])}）" if x.get("capex") else ""
        add("fcf", "warn", f"自由現金流為負 {big(x['fcf'])}{capex}")
    if x.get("capex") and x.get("revenue") and -x["capex"] / x["revenue"] >= 0.3:
        add("capex", "info", f"資本支出佔營收 {-x['capex'] / x['revenue']:.0%}")
    if x.get("inv_qoq") is not None and x.get("revenue_qoq") is not None and x["inv_qoq"] - x["revenue_qoq"] > 0.15:
        add("inventory", "warn", f"存貨增加比營收快（存貨 {x['inv_qoq']:+.0%}，營收 {x['revenue_qoq']:+.0%}）")
    past = [s for s in surprises if s.get("act") is not None]
    beats = 0
    for s in past:
        if s.get("surprise") is not None and s["surprise"] > 0:
            beats += 1
        else:
            break
    if beats >= 3:
        add("beats", "good", f"連續 {beats} 季 EPS 優於預期")
    t = (est or {}).get("trend", {}).get("0q")
    if t and t.get("current") and t.get("30d"):
        r = t["current"] / t["30d"] - 1
        if abs(r) >= 0.03:
            add("revisions", "good" if r > 0 else "warn", f"分析師近 30 天{'上修' if r > 0 else '下修'}本季 EPS 預估 {r:+.1%}")
    if val.get("pe") and val.get("fpe") and val["fpe"] < 0.6 * val["pe"]:
        add("fpe", "info", f"預估本益比 {val['fpe']:.1f} 遠低於目前 {val['pe']:.1f}：市場預期獲利大增，或認為現在是獲利高峰")
    shown = q[:SHOWN]
    for mark, what in MARKS:
        hit = [r["end"][:7] for r in reversed(shown) if r.get(mark)]
        if hit:
            add(mark, "info", f"近 {len(shown)} 季有 {len(hit)} 季{what}：{'、'.join(hit)}")
    d = d or {}
    fc, cc = d.get("fin_currency"), d.get("currency")
    if fc and cc and fc != cc:
        add("currency", "warn", f"財報幣別 {fc}、股價幣別 {cc}：每股數字比較前須按 ADR 比例與匯率換算")
    else:  # the same quarter: a report 10–75 days after its end
        for r in q[:4]:
            s = next((s for s in surprises if s.get("act") is not None and s.get("date") and 10 <= _days(r["end"], s["date"]) <= 75), None)
            if s and r.get("eps"):
                gap = abs(s["act"] - r["eps"]) / abs(r["eps"])
                if gap >= EPS_BASIS and abs(s["act"] - r["eps"]) > EPS_CENTS:
                    add("eps_basis", "info", f"截至 {r['end']} 這季，Yahoo 的實際 EPS {s['act']:.2f}（多為調整後）與財報的 GAAP 稀釋 EPS {r['eps']:.2f} "
                                             f"差 {gap:.1%}：比較預估用調整後，看獲利品質用 GAAP")
                break
    t4 = ttm(q)
    if t4 and t4["eps"] is not None and t4["eps"] <= 0:
        add("ttm_eps", "warn", f"近四季 EPS 合計 {t4['eps']:.2f}，不為正：P/E 與 PEG 不適用")
    rs = [(r, k, v) for r in shown for k, v in (r.get("restated") or {}).items()]
    if rs:
        nv = lambda k, v: f"{v:.2f}" if k == "eps" else big(v) if abs(v) >= 1e6 else f"{v:,.0f}"  # noqa: E731
        add("restated", "info", "SEC 後來重編了：" + "；".join(f"{r['end']} 的 {k} 原 {nv(k, r[k])}、重編 {nv(k, v)}" for r, k, v in rs[:4]))
    mm = [r for r in shown if r.get("rev_mismatch")]
    if mm:
        add("mismatch", "warn", "SEC 與 Yahoo 的營收差超過 2%（可能是營收科目定義不同，數字採 SEC）：" + "；".join(
            f"{r['end']} SEC {big(r['revenue'])}／Yahoo {big(r['rev_mismatch'])}" for r in mm[:4]))
    sec = d.get("sec")
    if sec is not None and not sec.get("used"):
        add("yahoo_only", "info", f"沒有 SEC 季度資料（{sec.get('why') or '非美國申報公司'}）：只有 Yahoo 約五季，算不出營收加速與八季 YoY")
    return out


def reactions(surprises: list, prices: pd.DataFrame | None) -> list:
    """The stock on each report: the opening gap, the day, and five sessions later (from the close before)."""
    if prices is None or prices.empty:
        return surprises
    o, c = prices["o"], prices["c"]
    idx = prices.index
    for s in surprises:
        if s.get("act") is None:
            continue
        ts = datetime.fromisoformat(s["time"]).astimezone(ET)
        d = pd.Timestamp(ts.date())
        after_close = ts.hour >= 16
        k = idx.searchsorted(d + pd.Timedelta(days=1)) if after_close else idx.searchsorted(d)
        if k <= 0 or k >= len(idx):
            continue
        s["gap"] = float(o.iloc[k] / c.iloc[k - 1] - 1)
        s["day"] = float(c.iloc[k] / c.iloc[k - 1] - 1)
        s["d5"] = float(c.iloc[k + 4] / c.iloc[k - 1] - 1) if k + 4 < len(idx) else None
        s["reaction_day"] = idx[k].date().isoformat()
    return surprises


def estimates(tk) -> dict:
    out = {}
    try:
        e, r, tr, rv = tk.earnings_estimate, tk.revenue_estimate, tk.eps_trend, tk.eps_revisions
    except Exception:  # analysis tables are optional
        return out
    def cell(df, p, col):
        return _num(df.at[p, col]) if df is not None and not df.empty and p in df.index and col in df.columns else None

    lab = {"0q": "本季", "+1q": "下一季", "0y": "今年度", "+1y": "明年度"}
    rows = []
    for p in ("0q", "+1q", "0y", "+1y"):
        rows.append({"period": p, "label": lab[p], "eps": cell(e, p, "avg"), "eps_low": cell(e, p, "low"), "eps_high": cell(e, p, "high"),
                     "eps_ago": cell(e, p, "yearAgoEps"), "eps_growth": cell(e, p, "growth"), "n": cell(e, p, "numberOfAnalysts"),
                     "rev": cell(r, p, "avg"), "rev_growth": cell(r, p, "growth"), "up30": cell(rv, p, "upLast30days"), "down30": cell(rv, p, "downLast30days")})
    out["rows"] = [x for x in rows if x["eps"] is not None or x["rev"] is not None]
    if tr is not None and not tr.empty:
        out["trend"] = {p: {"current": cell(tr, p, "current"), "7d": cell(tr, p, "7daysAgo"), "30d": cell(tr, p, "30daysAgo"),
                            "90d": cell(tr, p, "90daysAgo")} for p in tr.index}
    return out


def _surprises(tk) -> list:
    try:
        e = tk.get_earnings_dates(limit=12)
    except Exception:
        return []
    if e is None or e.empty:
        return []
    out = []
    for ts, row in e.sort_index(ascending=False).iterrows():
        est, act = _num(row.get("EPS Estimate")), _num(row.get("Reported EPS"))
        sur = _num(row.get("Surprise(%)"))
        out.append({"time": ts.isoformat(), "date": ts.astimezone(ET).date().isoformat(), "est": est, "act": act,
                    "surprise": sur / 100 if sur is not None else (act / est - 1 if act is not None and est not in (None, 0) else None)})
    return out


def _ratings(tk) -> list:
    try:
        u = tk.upgrades_downgrades
    except Exception:
        return []
    if u is None or u.empty:
        return []
    u = u.sort_index(ascending=False).head(10)
    act = {"up": "升評", "down": "降評", "main": "維持", "reit": "重申", "init": "首次評等"}
    return [{"date": pd.Timestamp(i).date().isoformat(), "firm": r.get("Firm"), "to": r.get("ToGrade"), "from": r.get("FromGrade"),
             "action": act.get(r.get("Action"), r.get("Action")), "target": _num(r.get("currentPriceTarget")), "prior": _num(r.get("priorPriceTarget"))}
            for i, r in u.iterrows()]


def _news(t: str, name: str | None = None) -> tuple:
    """Headlines Yahoo tags with this ticker, newest first, split in two: those that name the company, and the rest
    (sector and market pieces). Only 36% of tagged headlines were about the company (R44), so the tag alone is not
    enough. Ticker.news reads a feed Yahoo retired (it answers 404 since 2026-11 and yfinance reports that as an
    outage), so this asks Yahoo's search instead. `full`: Yahoo hosts the publisher's whole text at the link."""
    from . import news as N  # news imports this module
    try:
        n = yf.Search(t, max_results=0, news_count=20).news or []
    except Exception:  # the page and the reports work without headlines
        return [], []
    out = [{"title": x.get("title"), "time": x.get("providerPublishTime"), "source": x.get("publisher"), "url": x.get("link"),
            "full": x.get("publisher") in N.FULL_ON_YAHOO} for x in n if t in (x.get("relatedTickers") or []) and x.get("title")]
    out.sort(key=lambda x: x["time"] or 0, reverse=True)
    return [x for x in out if N.about(t, name, x["title"])][:8], [x for x in out if not N.about(t, name, x["title"])][:6]


def fetch(t: str, prices: pd.DataFrame | None = None) -> dict:
    tk = yf.Ticker(t)
    info = tk.info or {}
    sec, meta = None, {"used": False, "why": "非美國申報公司，或沒有季度 XBRL（外國發行人 20-F／6-K）"}
    try:
        sec = edgar(t)
        if sec:
            meta = {"used": True, "cik": sec["cik"], "currency": sec["currency"], "latest": list(sec["latest"])}
    except SecUnavailable as e:
        meta = {"used": False, "why": f"SEC 暫時無法取得（{e}）", "retry": True}
    q = quarters(tk.quarterly_income_stmt, tk.quarterly_cashflow, tk.quarterly_balance_sheet, sec)
    try:
        ann = annual(None, None, None, sec) if sec else annual(tk.income_stmt, tk.cashflow, tk.balance_sheet)
    except Exception:  # annual statements are optional: the tab works without them
        ann = []
    if not q:
        raise LookupError(f"{t} 沒有財報資料（ETF、指數或加密貨幣沒有財報）")
    mcap = _num(info.get("marketCap"))
    val = {"price": _num(info.get("currentPrice") or info.get("regularMarketPrice")), "mcap": mcap, "pe": _num(info.get("trailingPE")),
           "fpe": _num(info.get("forwardPE")), "ps": _num(info.get("priceToSalesTrailing12Months")), "ev_ebitda": _num(info.get("enterpriseToEbitda")),
           "fcf_yield": _ratio(_num(info.get("freeCashflow")), mcap), "div_yield": _num(info.get("dividendYield")), "beta": _num(info.get("beta")),
           "short": _num(info.get("shortPercentOfFloat")), "hi52": _num(info.get("fiftyTwoWeekHigh")), "lo52": _num(info.get("fiftyTwoWeekLow"))}
    if val["div_yield"] is not None and val["div_yield"] > 1:
        val["div_yield"] /= 100  # Yahoo moved this field from a fraction to percent at some point
    ana = {"mean": _num(info.get("targetMeanPrice")), "low": _num(info.get("targetLowPrice")), "high": _num(info.get("targetHighPrice")),
           "rec": info.get("recommendationKey"), "n": _num(info.get("numberOfAnalystOpinions"))}
    if ana["mean"] and val["price"]:
        ana["upside"] = ana["mean"] / val["price"] - 1
    est = estimates(tk)
    sur = reactions(_surprises(tk), prices)
    nxt = next((s["date"] for s in reversed(sur) if s["act"] is None and s["date"] >= date.today().isoformat()), None)
    cur, fin = info.get("currency") or "USD", info.get("financialCurrency") or info.get("currency") or "USD"
    name = info.get("longName") or info.get("shortName") or t
    company, other = _news(t, name)
    return {"t": t, "name": name, "sector": info.get("sector"), "industry": info.get("industry"),
            "currency": cur, "fin_currency": fin, "asof": datetime.now(ET).isoformat(timespec="minutes"), "valuation": val, "analyst": ana,
            "quarters": q, "annual": ann, "ttm": ttm(q), "sec": meta, "estimates": est, "surprises": sur, "next_earnings": nxt,
            "ratings": _ratings(tk), "news": company, "news_other": other, "flags": flags(q, val, est, sur, {"fin_currency": fin, "currency": cur, "sec": meta})}


def get(t: str, prices=None) -> dict:
    """Cached for the day; a failure is retried after ten minutes instead of being remembered, and so is a Yahoo-only
    result fetched while the SEC was unreachable."""
    day = date.today().isoformat()
    with _LOCK:
        hit = _CACHE.get(t)
        if hit and hit[0] == day and time.time() < hit[2]:
            return hit[1]
        if time.time() - _FAIL.get(t, 0.0) < 600:
            raise LookupError(f"{t} 的財報資料剛剛抓取失敗，稍後再試")
    try:
        data = fetch(t, prices() if callable(prices) else prices)
    except LookupError:
        raise
    except Exception as e:
        with _LOCK:
            _FAIL[t] = time.time()
        raise LookupError(f"Yahoo 暫時取不到 {t} 的財報（{e.__class__.__name__}），稍後再試") from e
    with _LOCK:
        _CACHE[t] = (day, data, time.time() + 600 if (data.get("sec") or {}).get("retry") else math.inf)
        _FAIL.pop(t, None)
    return data


def brief(d: dict, full: bool = False) -> str:
    """The numbers as compact text for the chat: what the assistant is told before the user's first question.
    full=True: the growth report's data sheet instead, every cell of cells(d) by its ref."""
    if full:
        return _sheet(d)
    cur = d["fin_currency"]
    big = lambda v: "-" if v is None else (f"{v / 1e9:,.2f}B" if abs(v) >= 1e9 else f"{v / 1e6:,.0f}M")  # noqa: E731
    p = lambda v, s=False: "-" if v is None else (f"{v:+.1%}" if s else f"{v:.1%}")  # noqa: E731
    dash = lambda v: "-" if v is None else v  # noqa: E731  (a missing field reads "-", not "None")
    v, a = d["valuation"], d["analyst"]
    lines = [f"公司：{d['name']}（{d['t']}）；產業：{d.get('sector') or '-'} / {d.get('industry') or '-'}；財報幣別 {cur}，股價幣別 {d['currency']}；資料時間 {d['asof']}",
             f"估值：市值 {big(v['mcap'])}；本益比 {v['pe'] or '-'}；預估本益比 {v['fpe'] or '-'}；股價營收比 {v['ps'] or '-'}；EV/EBITDA {v['ev_ebitda'] or '-'}；"
             f"自由現金流殖利率 {p(v['fcf_yield'])}；52 週 {v['lo52'] or '-'}–{v['hi52'] or '-'}；放空佔流通股 {p(v['short'])}",
             f"分析師：{int(a['n'] or 0)} 位，建議 {a.get('rec') or '-'}，平均目標 {a.get('mean') or '-'}（區間 {a.get('low') or '-'}–{a.get('high') or '-'}，相對現價 {p(a.get('upside'), True)}）",
             "最近幾季（新到舊；營收/營業利益/淨利單位為財報幣別，比較為比上季、比去年同期）："]
    for r in d["quarters"][:6]:
        acc = f"、加速 {r['revenue_acc'] * 100:+.1f} 個百分點" if r.get("revenue_acc") is not None else ""
        lines.append(f"- {r['end']}：營收 {big(r['revenue'])}（季 {p(r['revenue_qoq'], True)}、年 {p(r['revenue_yoy'], True)}{acc}）；毛利率 {p(r['gm'])}；"
                     f"營業利益率 {p(r['om'])}；營業利益 {big(r['op'])}；淨利 {big(r['ni'])}；EPS {r['eps'] if r['eps'] is not None else '-'}；"
                     f"一次性項目 {big(r['unusual'])}；營業現金流 {big(r['ocf'])}；資本支出 {big(r['capex'])}；自由現金流 {big(r['fcf'])}；現金 {big(r['cash'])}；負債 {big(r['debt'])}；存貨 {big(r['inventory'])}"
                     + (f"；剩餘履約義務 RPO {big(r['rpo'])}（SEC {r.get('form') or ''}，各期揭露口徑可能不同）" if r.get("rpo") is not None else ""))  # the report's BAL.rpo
    if d["surprises"]:
        lines.append("財報 EPS 預估 vs 實際，與股價反應（gap 開盤跳空、day 當天、d5 五天後）：")
        for s in d["surprises"][:8]:
            if s["act"] is None and s["date"] >= date.today().isoformat():
                lines.append(f"- {s['date']}：尚未公布，市場預估 EPS {dash(s['est'])}")
            elif s["act"] is None:
                lines.append(f"- {s['date']}：已公布，但 Yahoo 缺實際 EPS（預估 {dash(s['est'])}）")
            else:
                lines.append(f"- {s['date']}：預估 {dash(s['est'])}、實際 {s['act']}（{p(s['surprise'], True)}）；gap {p(s.get('gap'), True)}、day {p(s.get('day'), True)}、d5 {p(s.get('d5'), True)}")
    for r in (d["estimates"] or {}).get("rows", []):
        lines.append(f"預估 {r['label']}：EPS {dash(r.get('eps'))}（{dash(r.get('n') and int(r['n']))} 位，區間 {dash(r.get('eps_low'))}–{dash(r.get('eps_high'))}，"
                     f"年增 {p(r.get('eps_growth'), True)}）；營收 {big(r.get('rev'))}（年增 {p(r.get('rev_growth'), True)}）；近 30 天上修 {dash(r.get('up30'))} / 下修 {dash(r.get('down30'))}")
    tr = (d["estimates"] or {}).get("trend", {})
    for k, x in tr.items():
        if x.get("current") and x.get("90d"):
            lines.append(f"EPS 預估變化 {k}：現在 {x['current']}、30 天前 {x['30d']}、90 天前 {x['90d']}")
    if d["ratings"]:
        lines.append("最近評等：" + "；".join(f"{r['date']} {r['firm']} {r['action']} {r['to'] or ''}，目標 {r['target'] or '-'}（原 {r['prior'] or '-'}）" for r in d["ratings"][:6]))
    if d["news"]:
        lines.append("Yahoo 最新標題：" + "；".join(f"{n['title']}（{n.get('source') or ''}）" for n in d["news"][:6]))
    if d["flags"]:
        lines.append("系統自動標記：" + "；".join(f["text"] for f in d["flags"]))
    if d.get("next_earnings"):
        lines.append(f"下一次財報：{d['next_earnings']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------- the growth report's numbers
class Cell(TypedDict):
    label: str
    value: float | None
    unit: str  # a currency | '<currency>/股' | '%' | 'pp' | 'x' | '股' | 'Yahoo 口徑'
    period: str
    source: str  # 'SEC' | 'Yahoo'
    filed: str | None
    derived: str | None


METRIC = {  # key -> (label, unit kind, the statement lines it comes from): the vocabulary of the cell table
    "revenue": ("營收", "money", ("revenue",)),
    "revenue_yoy": ("營收 YoY", "pct", ("revenue",)),
    "revenue_acc": ("營收加速（本季 YoY − 前季 YoY）", "pp", ("revenue",)),
    "gm": ("毛利率", "pct", ("gross", "revenue")),
    "gm_dy": ("毛利率比去年同期", "pp", ("gross", "revenue")),
    "om": ("營業利益率", "pct", ("op", "revenue")),
    "om_dy": ("營業利益率比去年同期", "pp", ("op", "revenue")),
    "ni": ("淨利", "money", ("ni",)),
    "eps": ("稀釋 EPS", "eps", ("eps",)),
    "eps_yoy": ("稀釋 EPS YoY", "pct", ("eps",)),
    "ocf": ("營業現金流", "money", ("ocf",)),
    "capex": ("資本支出（流出為負）", "money", ("capex",)),
    "fcf": ("自由現金流（CFO − 資本支出）", "money", ("ocf", "capex")),
    "fcf_m": ("自由現金流／營收", "pct", ("ocf", "capex", "revenue")),
    "cfo_ni": ("營業現金流／淨利", "x", ("ocf", "ni")),
    "sbc_m": ("股權薪酬／營收", "pct", ("sbc", "revenue")),
}
Q_REFS = ("revenue", "revenue_yoy", "revenue_acc", "gm", "gm_dy", "om", "om_dy", "eps", "eps_yoy", "ocf", "capex", "fcf", "fcf_m")
FY_REFS = ("revenue", "revenue_yoy", "gm", "om", "ni", "eps", "ocf", "capex", "fcf", "fcf_m", "cfo_ni")
TTM_REFS = ("revenue", "gm", "om", "ni", "eps", "ocf", "capex", "fcf", "fcf_m", "cfo_ni", "sbc_m")
HEADLINE = ("Q0.revenue_yoy", "Q0.revenue_acc", "Q0.gm", "Q0.om", "TTM.fcf", "TTM.cfo_ni", "TTM.eps", "VAL.fpe", "VAL.price")  # what 上一版→本次 compares


def cells(d: dict) -> dict:
    """The ONE table of addressable numbers, ref -> Cell, in the sheet's order: Q0..Q7, FY0..FY4, TTM, CAGR, BAL, VAL,
    CONS. A report's evidence points at a ref; the value, period and source shown are always this table's. Cells
    without a value are kept, so the model sees the gap."""
    fin, cur = d["fin_currency"], d["currency"]
    unit = {"money": fin, "eps": f"{fin}/股", "pct": "%", "pp": "pp", "x": "x"}
    out = {}

    def put(ref, label, value, u, period, source, filed=None, derived=None):
        out[ref] = {"label": label, "value": value, "unit": u, "period": period, "source": source, "filed": filed, "derived": derived}

    def series(prefix, rows, keys, what):
        for i, r in enumerate(rows):
            per = f"{r['label']}，截至 {r['end']}" if r.get("label") else f"截至 {r['end']} 的{what}"
            for k in keys:
                label, u, inputs = METRIC[k]
                how = "、".join(dict.fromkeys(m for f in inputs if (m := (r.get("derived") or {}).get(f))))
                put(f"{prefix}{i}.{k}", label, r.get(k), unit[u], per, r.get("src") or "Yahoo", r.get("filed"), how or None)

    q, a, t = d["quarters"], (d.get("annual") or [])[:5], d.get("ttm") or {}
    series("Q", q[:SHOWN], Q_REFS, "一季")
    series("FY", a, FY_REFS, "財年")
    for k in TTM_REFS:
        put(f"TTM.{k}", f"近四季{METRIC[k][0]}", t.get(k), unit[METRIC[k][1]], f"近四季，截至 {t['end']}" if t else "近四季不連續或不足，未計算",
            t.get("src") or "Yahoo", t.get("filed"), "四季合計；比率用合計的分子與分母")
    ar = [r for r in a if r.get("revenue")]
    n = len(ar) - 1
    put("CAGR.revenue", f"營收 CAGR（{max(n, 0)} 個年度間隔）", cagr(ar[-1]["revenue"], ar[0]["revenue"], n) if n > 0 else None, "%",
        f"{ar[-1]['end']}～{ar[0]['end']}" if ar else "年度資料不足", ar[0].get("src") or "Yahoo" if ar else "Yahoo", None, "(期末／期初)^(1/n) − 1")
    newest = lambda *ks: next((r for r in q if all(r.get(k) is not None for k in ks)), q[0] if q else {})  # noqa: E731
    for k, label, u, ks in (("cash", "現金與短期投資", fin, ("cash",)), ("debt", "有息債務（SEC 不含租賃；Yahoo 為總債務）", fin, ("debt",)),
                            ("net_cash", "淨現金（現金 − 債務）", fin, ("cash", "debt")), ("inventory", "存貨", fin, ("inventory",)),
                            ("rpo", "剩餘履約義務 RPO", fin, ("rpo",)), ("shares", "稀釋加權股數（最新一季）", "股", ("dil_shares",))):
        r = newest(*ks)
        v = r["cash"] - r["debt"] if k == "net_cash" and r.get("cash") is not None and r.get("debt") is not None else r.get(ks[0]) if k != "net_cash" else None
        put(f"BAL.{k}", label, v, u, f"截至 {r['end']}" if r else "-", r.get("src") or "Yahoo", r.get("filed"),
            "、".join(m for f in ks if (m := (r.get("derived") or {}).get(f))) or None)
    val = d["valuation"]
    for k, label, u in (("price", "股價 P_0", f"{cur}/股"), ("mcap", "市值", cur), ("pe", "本益比（TTM）", "x"), ("fpe", "預估本益比", "x"),
                        ("ps", "股價營收比", "x"), ("ev_ebitda", "EV/EBITDA", "x"), ("fcf_yield", "自由現金流殖利率", "%")):
        put(f"VAL.{k}", label, val.get(k), u, f"Yahoo 快照 {d['asof']}", "Yahoo")
    est = d.get("estimates") or {}
    eu, mu = (f"{cur}/股", cur) if cur == fin else ("Yahoo 口徑", "Yahoo 口徑")
    for r in est.get("rows") or []:
        tr = (est.get("trend") or {}).get(r["period"]) or {}
        r30 = tr["current"] / tr["30d"] - 1 if tr.get("current") and tr.get("30d") else None
        per = f"{r['label']}（{r['period']}），Yahoo 快照 {d['asof']}"
        for k, label, v, u, how in (("eps", "EPS 預估（共識）", r.get("eps"), eu, None), ("eps_growth", "EPS 預估年增", r.get("eps_growth"), "%", None),
                                    ("rev", "營收預估（共識）", r.get("rev"), mu, None), ("rev_growth", "營收預估年增", r.get("rev_growth"), "%", None),
                                    ("rev30", "EPS 預估 30 天變化（同一目標期間）", r30, "%", "現在 ÷ 30 天前 − 1")):
            put(f"CONS.{r['period']}.{k}", label, v, u, per, "Yahoo", None, how)
    return out


def fmt(v, unit: str) -> str:
    """A cell's value as the sheet and the report print it."""
    if v is None:
        return "—"
    if unit == "%":
        return f"{v:.1%}"
    if unit == "pp":
        return f"{v * 100:+.1f} 個百分點"
    if unit == "x":
        return f"{v:.2f} 倍"
    if unit == "股":
        return f"{v / 1e6:,.1f}M 股"
    if unit.endswith("/股"):
        return f"{v:,.2f} {unit}"
    a = abs(v)
    return f"{v / 1e9:,.2f}B {unit}" if a >= 1e9 else f"{v / 1e6:,.1f}M {unit}" if a >= 1e6 else f"{v:,.2f} {unit}"


def _sheet(d: dict) -> str:
    """The growth report's data sheet (the model reads it on stdin): every cell by its ref, the flags, P_0 with its time."""
    sec, v = d.get("sec") or {}, d["valuation"]
    src = (f"SEC EDGAR XBRL companyfacts（CIK {sec['cik']}，最新申報 {' '.join(sec['latest'])}）＋ Yahoo Finance（報價、預估、評等）" if sec.get("used")
           else f"Yahoo Finance（{sec.get('why') or '沒有 SEC 季度資料'}）")
    lines = [f"【分析識別】{d['name']}（{d['t']}）；產業 {d.get('sector') or '-'} / {d.get('industry') or '-'}；財報幣別 {d['fin_currency']}，股價幣別 {d['currency']}",
             f"【資料來源】{src}；Yahoo 資料時間 {d['asof']}（美東）",
             f"【P_0】{fmt(v.get('price'), d['currency'] + '/股')}，Yahoo 報價，時間 {d['asof']}，可能延遲",
             "【系統計算】每列：ref ｜ 項目 ｜ 值 ｜ 期間 ｜ 來源／發布日 ｜ 推導；— 表示沒有資料",
             *(f"{k} ｜ {c['label']} ｜ {fmt(c['value'], c['unit'])} ｜ {c['period']} ｜ {c['source']}{' ' + c['filed'] if c['filed'] else ''} ｜ {c['derived'] or '—'}"
               for k, c in cells(d).items())]
    if d.get("flags"):
        lines += ["【系統標記】（code：說明）", *(f"- {f.get('code')}：{f['text']}" for f in d["flags"])]
    sur = [s for s in d.get("surprises") or [] if s.get("act") is not None][:8]
    if sur:
        lines += ["【財報 EPS：預估 vs 實際（Yahoo；實際值多為調整後，財報為 GAAP）】",
                  *(f"- {s['date']}：預估 {'-' if s.get('est') is None else s['est']}、實際 {s['act']}" + ("" if s.get("surprise") is None else f"（{s['surprise']:+.1%}）") for s in sur)]
    if d.get("next_earnings"):
        lines.append(f"【下一次財報】{d['next_earnings']}")
    news = [n for n in d.get("news") or [] if n.get("title")]
    if news:  # leads for item 11 only: a headline is not evidence until its page is read
        lines += ["【Yahoo 最新標題】只是線索；要用在第 11 項，須讀原文並列在 sources。標「Yahoo 有全文」的可以直接讀後面的網址（原站回 403 時用它）",
                  *(f"- {_day(n.get('time'))} {n['title']}（{n.get('source') or '來源未標'}{'，Yahoo 有全文 ' + n['url'] if n.get('full') and n.get('url') else ''}）" for n in news)]
    return "\n".join(lines)


def _day(x) -> str:
    """A news item's time (an ISO string or epoch seconds, as Yahoo sends either) as YYYY-MM-DD."""
    if isinstance(x, (int, float)) and not isinstance(x, bool):
        return datetime.fromtimestamp(x, timezone.utc).strftime("%Y-%m-%d")
    return x[:10] if isinstance(x, str) and len(x) >= 10 else "日期未標"


def facts(d: dict) -> dict:
    """What a growth report is built from, frozen when it starts and stored in its version: the sheet the model reads,
    the cells its evidence points at, the HEADLINE numbers the next version compares, P_0, the currencies, the traps."""
    c, v, sec = cells(d), d["valuation"], d.get("sec") or {}
    growth = next((r.get("eps_growth") for r in (d.get("estimates") or {}).get("rows") or [] if r["period"] == "+1y"), None)
    src = [{"id": "SEC", "title": f"SEC EDGAR XBRL companyfacts（CIK {sec['cik']}）", "url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{sec['cik']:010d}.json",
            "date": sec["latest"][1]}] if sec.get("used") else []
    return {"t": d["t"], "name": d["name"], "asof": d["asof"], "sheet": _sheet(d), "cells": c,
            "headline": [{"ref": r, "label": c[r]["label"], "unit": c[r]["unit"], "value": c[r]["value"]} for r in HEADLINE if r in c],
            "p0": {"price": v.get("price"), "currency": d["currency"], "asof": d["asof"], "source": "Yahoo", "note": "Yahoo 報價，可能延遲"},
            "currency": d["currency"], "fin_currency": d["fin_currency"], "traps": [f for f in d.get("flags") or [] if f.get("code") in TRAPS],
            "sources": src + [{"id": "Yahoo", "title": "Yahoo Finance（報價、財報、分析師預估）", "url": f"https://finance.yahoo.com/quote/{d['t']}", "date": d["asof"]}],
            "peg_in": {"pe": v.get("fpe"), "growth": growth}}


@dataclass(frozen=True)
class ScenarioIn:
    """One valuation scenario's inputs as the model proposes them. The report schema's scenario fields are generated
    from these fields and their metadata, so the two never drift."""
    method: Literal["每股倍數", "企業價值倍數"] = field(metadata={"desc": "每股倍數：每股 EPS 或 FCF × P/E 或 P/FCF；企業價值倍數：營收或 EBITDA × EV 倍數，加淨現金後除以股數"})
    years: float = field(metadata={"desc": "n：估值日到期末的年數，大於 0"})
    metric: float = field(metadata={"desc": "期末基本面，財報幣別：每股 EPS／FCF（每股倍數），或總營收／EBITDA（企業價值倍數）"})
    multiple: float = field(metadata={"desc": "期末倍數：P/E、P/FCF、EV/Sales 或 EV/EBITDA"})
    r_e: float = field(metadata={"desc": "股權成本，小數（0.10 = 10%）"})
    net_cash: float | None = field(metadata={"desc": "企業價值倍數用：期末現金與非營運資產 − 有息債務 − 優先股 − 少數股權，財報幣別；每股倍數填 null"})
    shares: float | None = field(metadata={"desc": "企業價值倍數用：期末稀釋股數；每股倍數填 null"})
    fx: float = field(metadata={"desc": "每股價值從財報幣別換成報價證券的係數（ADR 比例 × 匯率）；同幣別同證券填 1"})


def value(s: ScenarioIn, p0: float | None, fin_currency: str, currency: str) -> dict:
    """One scenario per references/valuation.md: P_n = metric × multiple × fx (per share), or (metric × multiple +
    net_cash) ÷ shares × fx (EV); V_0 = P_n ÷ (1 + r_e)^n; upside = V_0/P_0 − 1; margin of safety = 1 − P_0/V_0;
    period return = P_n/P_0 − 1; annualized = (P_n/P_0)^(1/n) − 1. A value it cannot compute is None, with `why`."""
    out = dict.fromkeys(("p_n", "v_0", "upside", "mos", "ret", "ann", "why"))
    out["note"] = "價格法簡化：未計股利、交易成本、稅費與匯率變動"
    nums = [s.years, s.metric, s.multiple, s.r_e, s.fx] + [x for x in (s.net_cash, s.shares) if x is not None]
    if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in nums):
        return {**out, "why": "輸入不是有限的數字"}
    if s.years <= 0 or s.r_e <= -1 or s.fx <= 0:
        return {**out, "why": "年數須大於 0、折現率大於 −100%、換算係數大於 0"}
    if fin_currency != currency and s.fx == 1:
        return {**out, "why": f"財報幣別 {fin_currency} 與股價幣別 {currency} 不同，須填 ADR 比例 × 匯率"}
    if s.method == "每股倍數":
        if s.metric <= 0:
            return {**out, "why": "負的 EPS／FCF 不使用倍數"}
        p_n = s.metric * s.multiple * s.fx
    else:
        if s.net_cash is None or not s.shares or s.shares <= 0:
            return {**out, "why": "企業價值倍數須填淨現金與正的股數"}
        equity = s.metric * s.multiple + s.net_cash
        if equity <= 0:
            return {**out, "why": "股權價值非正：說明財務困境，不能當成負股價"}
        p_n = equity / s.shares * s.fx
    if p_n <= 0:
        return {**out, "why": "期末價值非正"}
    v_0 = p_n / (1 + s.r_e) ** s.years
    out.update(p_n=p_n, v_0=v_0)
    if p0 and p0 > 0:
        out.update(upside=v_0 / p0 - 1, mos=1 - p0 / v_0, ret=p_n / p0 - 1, ann=(p_n / p0) ** (1 / s.years) - 1)
    else:
        out["why"] = "沒有可靠的當前報價：估值空間與報酬不計算"
    return out


def peg(pe: float | None, growth: float | None) -> float | None:
    """PEG = P/E ÷ EPS growth in percent (30 ÷ 20 = 1.5, never 30 ÷ 0.20); growth is a fraction. None for P/E ≤ 0 or growth ≤ 0."""
    return pe / (growth * 100) if pe and growth and pe > 0 and growth > 0 else None


SENS = ((0.9, 1.0, 1.1), (0.8, 1.0, 1.2))  # the base scenario's metric × these, its multiple × these: a fixed 3×3 (程式慣例)


def valuation(scenarios: Mapping, f: dict) -> dict:
    """The report's section 4 numbers from scenarios {name: ScenarioIn | why it is unusable} and facts(): each scenario's
    value(), the base scenario's 3×3 V_0 sensitivity, and PEG (forward P/E ÷ next fiscal year's consensus EPS growth)."""
    p0, fc, cc = f["p0"]["price"], f["fin_currency"], f["currency"]
    out = {k: value(s, p0, fc, cc) if isinstance(s, ScenarioIn) else {**dict.fromkeys(("p_n", "v_0", "upside", "mos", "ret", "ann")), "why": s}
           for k, s in scenarios.items()}
    b = scenarios.get("基準")
    grid = [[value(replace(b, metric=b.metric * x, multiple=b.multiple * m), p0, fc, cc)["v_0"] for m in SENS[1]] for x in SENS[0]] if isinstance(b, ScenarioIn) else None
    pi, bad = f.get("peg_in") or {}, any(t.get("code") == "ttm_eps" for t in f.get("traps") or [])
    return {"p0": p0, "currency": cc, "scenarios": out,
            "sens": {"metric": SENS[0], "multiple": SENS[1], "v_0": grid, "note": "程式慣例：基準情境的期末基本面 ×0.9／1／1.1、倍數 ×0.8／1／1.2"},
            "peg": {"value": None if bad else peg(pi.get("pe"), pi.get("growth")), "pe": pi.get("pe"), "growth": pi.get("growth"),
                    "note": "近四季 EPS 不為正：PEG 不適用" if bad else "預估本益比 ÷ 明年度 EPS 共識年增（百分數）；市場共識（Yahoo）"}}
