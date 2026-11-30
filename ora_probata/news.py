"""Company events for the watchlist: new 8-Ks from data.sec.gov and Yahoo headlines, graded, kept in data/events.jsonl,
and pushed through the radar's channels when severe. Measured in research/news_app_measure.md (R44): Yahoo keeps 5.6% of
90 days of 8-Ks and only 36% of its ticker-tagged headlines are about the company, so 8-Ks are read from the SEC and
headlines must name the company. A risk and reading aid only: the 8-K study found no drift after news, nothing here is a
trade signal. Not investment advice.

An event: {id, t, kind '8-K'|'news', at (UTC, when it was filed or published), seen (UTC, when this app first saw it),
level 'critical'|'info', type, title, url, source, items}."""
import json
import logging
import re
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import fundamentals as F

log = logging.getLogger("quantdesk.news")
DIR = Path(__file__).parent.parent / "data"
LOG, NAMES_F = DIR / "events.jsonl", DIR / "news_names.json"
LOCK = threading.RLock()
EVENTS: dict = {}  # id -> event
PUSH_AGE = 48 * 3600  # an event older than this when first seen is history: recorded, never pushed
SEC_EVERY, NEWS_EVERY = 600, 1800
SCAN: dict = {}  # source -> its last pass: when it started, how long it took, what it added, how it failed

ITEM = {"1.01": "簽訂重大合約", "1.02": "終止重大合約", "1.03": "破產或接管", "1.05": "重大資安事件", "2.01": "完成收購或處分資產",
        "2.02": "財報", "2.03": "新增債務", "2.04": "債務加速到期或違約", "2.05": "重組或裁員", "2.06": "資產減損",
        "3.01": "下市或不符上市標準通知", "3.02": "私募發行股份", "3.03": "股東權利變更", "4.01": "更換簽證會計師",
        "4.02": "先前財報不可信賴（重編）", "5.01": "控制權變更", "5.02": "董事或高層異動", "5.03": "章程修訂", "5.07": "股東會表決結果",
        "7.01": "公平揭露", "8.01": "其他重大事項"}
SEVERE = ("1.03", "1.05", "2.04", "4.01", "4.02")  # severe by the item code alone
MERGER = ("2.01", "5.01")  # a 3.01 filed with these is the delisting that follows a completed takeover
# Phrases looked up in the filing's text through EDGAR full-text search (the documents themselves answer 403 without an
# email in the User-Agent, which this project never sends). Tight on purpose: debt and underwriting exhibits are full
# of "complaint" and "resignation".
PHRASES = (("監管處分或調查", '"consent order" OR "cease and desist" OR subpoena OR "civil investigative demand" OR "Wells notice" OR "civil money penalty"'),
           ("重編或內控重大缺失", '"non-reliance" OR "material weakness" OR "restate its" OR "restatement of previously"'),  # a bare "restatement of" is every amended-and-restated plan and credit agreement (4 false flags in 90 days, R44)
           ("暫停或撤回（財測、股利或回購）", '"suspended its" OR "withdrawing its" OR "withdrew its" OR "suspending its" OR "suspending the dividend" OR "suspend the dividend"'))
# Headlines: severe wording, and the publishers allowed to raise a flag (wire services carry law-firm advertisements
# worded like investigations, so a press release never flags).
SEVERE_TITLE = re.compile(r"\b(restat\w+|subpoena\w*|sues|sued|charges|charged|indict\w+|fraud|probe[sd]?|investigat\w+|bankruptcy|chapter 11|default(s|ed)?|"
                          r"delist\w+|auditor (resigns|quits)|recall(s|ed)?|grounded|grounding|data breach|hacked|cyberattack|"
                          r"(withdraws?|pulls?|suspends?|scraps?) (its |full-year |annual )?(guidance|outlook|forecast)|consent order|short[- ]seller)\b", re.I)
TIER1 = {"Bloomberg": "bloomberg.com", "Reuters": "reuters.com", "The Wall Street Journal": "wsj.com", "Barrons.com": "barrons.com",
         "Associated Press": "apnews.com", "CNBC": "cnbc.com", "Financial Times": "ft.com", "The New York Times": "nytimes.com",
         "The Guardian": "theguardian.com"}
WIRES = {"Business Wire": "businesswire.com", "PR Newswire": "prnewswire.com", "GlobeNewswire": "globenewswire.com"}
FULL_ON_YAHOO = ("Bloomberg", "Reuters", "Associated Press", "Investing.com", *WIRES)  # R44: Yahoo hosts their whole text; WSJ and Barron's are teasers
SUFFIX = re.compile(r",?\s+(inc|incorporated|corp|corporation|co|company|companies|ltd|limited|plc|holdings?|group|n\.?v|s\.?a|se|ag|"
                    r"class [abc]|adr|common stock|ordinary shares|platforms|technologies|technology|& co)\.?$", re.I)
GENERIC = {"general", "united", "american", "international", "advanced", "applied", "morgan", "bank", "texas", "trade", "home", "wells",
           "goldman", "analog", "super", "walt", "first", "national", "global", "capital", "digital", "energy", "the"}
ALIAS = {"GOOGL": ("Google", "Alphabet", "YouTube", "Waymo"), "META": ("Meta", "Instagram", "Facebook", "WhatsApp"), "MSTR": ("Strategy", "MicroStrategy"),
         "BRK-B": ("Berkshire", "Buffett"), "RTX": ("RTX", "Raytheon", "Pratt & Whitney"), "T": ("AT&T",), "C": ("Citigroup", "Citi"), "V": ("Visa",),
         "JPM": ("JPMorgan", "JP Morgan", "Dimon"), "GS": ("Goldman Sachs", "Goldman"), "MS": ("Morgan Stanley",), "WFC": ("Wells Fargo",),
         "BAC": ("Bank of America", "BofA"), "GE": ("GE Aerospace", "General Electric"), "KO": ("Coca-Cola", "Coke"), "PG": ("Procter & Gamble", "P&G"),
         "UNH": ("UnitedHealth", "Optum"), "TSM": ("TSMC", "Taiwan Semiconductor"), "AMD": ("AMD", "Advanced Micro Devices"), "LLY": ("Eli Lilly", "Lilly"),
         "HD": ("Home Depot",), "DIS": ("Disney",), "AMAT": ("Applied Materials",), "TXN": ("Texas Instruments",), "TTD": ("Trade Desk",),
         "SMCI": ("Super Micro", "Supermicro"), "ADI": ("Analog Devices",), "LRCX": ("Lam Research",), "AMZN": ("Amazon", "AWS"), "MSFT": ("Microsoft",),
         "CRM": ("Salesforce",), "NOW": ("ServiceNow",), "MA": ("Mastercard",), "MCD": ("McDonald",), "UPS": ("United Parcel", "UPS"),
         "IBM": ("IBM",), "CAT": ("Caterpillar",), "BA": ("Boeing",), "XOM": ("Exxon",), "CVX": ("Chevron",), "ABBV": ("AbbVie",)}


def _utc(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


PERIODIC = {"10-Q": "季報", "10-K": "年報"}
PERIODIC_SEVERE = False  # R45, 2026-11-10: the phrases hit 43 of 134 periodic reports of the followed stocks in 90 days (32%, over the 20% written beforehand)


# ---------------------------------------------------------------- grading (pure)
def grade_8k(items: list, hits: tuple = ()) -> tuple:
    """(level, type) of an 8-K from its item codes and the phrase groups found in its text."""
    items = [i for i in items if i != "9.01"]
    sev = [i for i in items if i in SEVERE]
    if "3.01" in items and not any(m in items for m in MERGER):
        sev.append("3.01")
    if sev:
        return "critical", "、".join(ITEM[i] for i in sev)
    if hits:
        return "critical", "、".join(hits)
    return "info", "、".join(ITEM.get(i, i) for i in items) or "8-K"


def grade_periodic(form: str, hits: tuple = (), severe: bool | None = None) -> tuple:
    """(level, type) of a 10-Q or 10-K from the phrase groups in its text. Whether a hit is severe was decided by a
    rule written before the count (research/news_app_measure.md, section 五): only if the phrases hit no more than 20%
    of the followed stocks' periodic reports, because a large company's legal-proceedings note says "subpoena" every
    quarter."""
    severe = PERIODIC_SEVERE if severe is None else severe
    if hits and severe:
        return "critical", f"{PERIODIC[form]}提到：" + "、".join(hits)
    return "info", PERIODIC[form] + (f"（內文提到{'、'.join(hits)}）" if hits else "")


def names(t: str, name: str | None) -> tuple:
    """What a headline may call the company: its aliases, its name without the legal suffix, and the first word of
    that name when it is distinctive. The ticker is not a name: see about()."""
    out = list(ALIAS.get(t, ()))
    n = (name or "").strip()
    while n and SUFFIX.search(n):
        n = SUFFIX.sub("", n).strip(" ,.")
    if n:
        out.append(n)
        first = re.split(r"[\s,]+", n)[0]
        if len(first) >= 4 and first.lower() not in GENERIC:
            out.append(first)
    return tuple(dict.fromkeys(out))


ANALYST_BANKS = {"GS", "MS", "JPM", "C", "BAC", "WFC"}  # their names lead headlines about other companies' ratings
ANALYST_VERB = re.compile(r"\s+(?:just\s+)?(?:sees?|says?|calls?|adds?|added|loads?|upgrades?|downgrades?|adjusts?|raises?|cuts?|trims?|initiates?|maps?|thinks?|"
                          r"expects?|stays?|names?|picks?|analysts?|strategists?|maintains?|reiterates?|keeps?|lifts?|lowers?|boosts?|slashes?|starts?)\b", re.I)
ROUNDUP = re.compile(r"\b(and more stocks|stocks that|stocks to watch|roundup|week in review|market talk|movers)\b", re.I)


def _find(n: str, title: str):
    return re.search(rf"(?<![A-Za-z0-9&]){re.escape(n)}(?![A-Za-z0-9&])", title, 0 if n.isupper() and len(n) <= 5 else re.I)


def about(t: str, name: str | None, title: str, book: dict | None = None) -> bool:
    """The headline is about the company, by three rules tuned on the R44 samples and accepted on the R45 holdout:
    it names the company (the bare ticker only counts as '(MU)', '$MU', 'NASDAQ: MU' or 'MU Stock' at the start: NET,
    NOW, ARM and SPY are also words in capitalised wire headlines); the name is not one item of a list or a market
    roundup; and a bank's name is not there as the analyst of another company. `book`: other tickers' names, for the
    last rule (the built-in aliases are always used)."""
    title = title or ""
    hits = [m for m in (_find(n, title) for n in names(t, name)) if m]
    if not hits:
        k = re.escape(t.replace("-", "."))
        return bool(re.search(rf"\({k}\)|\${k}(?![A-Za-z])|(?:NASDAQ|NYSE|Nasdaq)\s*:\s*{k}(?![A-Za-z])|^{k} (?:Stock|stock|Shares|shares)\b", title))
    m = min(hits, key=lambda m: m.start())
    if ROUNDUP.search(title):
        return False
    listed = re.search(r"[,;]\s*(?:and\s+)?$", title[:m.start()]) and (re.match(r"\s*(?:[,;]|and\b)", title[m.end():]) or re.search(r"\band\s+$", title[:m.start()]))
    if listed and len(re.findall(r"[,;]", title)) >= 2:
        return False
    if t in ANALYST_BANKS and ANALYST_VERB.match(title[m.end():]):
        others = {**{k: v for k, v in ALIAS.items()}, **{k: names(k, v) for k, v in (book or {}).items()}}
        if any(k != t and any(_find(n, title) for n in ns) for k, ns in others.items()):
            return False
    return True


def grade_news(t: str, name: str | None, x: dict, book: dict | None = None) -> tuple | None:
    """(level, type) of a Yahoo headline, or None when it is not about the company or not from a source worth keeping."""
    pub, title = x.get("publisher") or "", x.get("title") or ""
    if pub not in TIER1 and pub not in WIRES or not about(t, name, title, book):
        return None
    m = SEVERE_TITLE.search(title) if pub in TIER1 else None
    return ("critical", f"報導：{m.group(0)}") if m else ("info", "新聞稿" if pub in WIRES else "報導")


# ---------------------------------------------------------------- store
def load():
    with LOCK:
        EVENTS.clear()
        try:
            for line in LOG.read_text(encoding="utf-8").splitlines():
                try:
                    e = json.loads(line)
                    EVENTS[e["id"]] = e
                except (ValueError, KeyError, TypeError):
                    continue  # a line cut short by a crash mid-write
        except FileNotFoundError:
            pass


def add(e: dict, now: float, alert=None) -> bool:
    """Record a new event once; a severe one seen within PUSH_AGE of its time goes out through `alert`."""
    with LOCK:
        if e["id"] in EVENTS:
            return False
        e = {**e, "seen": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")}
        EVENTS[e["id"]] = e
        DIR.mkdir(exist_ok=True)
        with LOG.open("a", encoding="utf-8") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    if alert and e["level"] == "critical" and now - _utc(e["at"]).timestamp() <= PUSH_AGE:
        alert("critical", "event", f"{e['t']} {e['type']}", f"{e['title']}（{e['source']}）", f"event:{e['id']}", now)
    return True


def recent(days: int = 30, t: str | None = None, now: float | None = None) -> list:
    """Events of the last `days`, newest first."""
    cut = (datetime.fromtimestamp(now or time.time(), timezone.utc) - timedelta(days=days)).isoformat()
    with LOCK:
        out = [e for e in EVENTS.values() if e["at"] >= cut and (t is None or e["t"] == t) and not e.get("test")]
    return sorted(out, key=lambda e: e["at"], reverse=True)


def latest(now: float | None = None, days: int = 7) -> dict:
    """Each stock's most severe, then newest, event of the last week: the 股票清單 column."""
    out = {}
    for e in reversed(recent(days, now=now)):
        if e["t"] not in out or e["level"] == "critical" or out[e["t"]]["level"] != "critical":
            out[e["t"]] = e
    return out


def reason(t: str, start: datetime, end: datetime) -> str | None:
    """What was filed or reported for the stock between two moments (the last close and this close): the label a
    `news` drop carries. 8-Ks first, then severe headlines, then any kept headline."""
    with LOCK:
        ev = [e for e in EVENTS.values() if e["t"] == t and start < _utc(e["at"]) <= end and not e.get("test")]
    if not ev:
        return None
    ev.sort(key=lambda e: (e["kind"] != "8-K", e["level"] != "critical", e["at"]))
    e = ev[0]
    return f"8-K {e['type']}" if e["kind"] == "8-K" else f"{e['kind']} {e['type']}" if e["kind"] in PERIODIC else f"{e['source']}：{e['title']}"


# ---------------------------------------------------------------- sources
def _fts(url: str, tries: int = 3) -> dict:
    """EDGAR full-text search answers 500 now and then (seen in the R44 replay): asked again before giving up."""
    for i in range(tries):
        try:
            return F._sec_get(url)
        except F.SecUnavailable:
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def text_hits(cik: int, acc: str, at: datetime, form: str = "8-K") -> tuple:
    """The phrase groups found in this filing's own body (and, for an 8-K, its press-release exhibits). A filing
    accepted after 17:30 New York time carries the next business day's filing date, so the search spans five days."""
    out, parts = [], ("8-K", "EX-99") if form == "8-K" else (form,)
    for label, q in PHRASES:
        u = "https://efts.sec.gov/LATEST/search-index?" + urllib.parse.urlencode(
            {"q": q, "forms": form, "ciks": f"{cik:010d}", "dateRange": "custom", "startdt": (at - timedelta(days=1)).date().isoformat(),
             "enddt": (at + timedelta(days=4)).date().isoformat()})
        for h in (_fts(u).get("hits") or {}).get("hits") or []:
            if h.get("_id", "").startswith(acc) and str((h.get("_source") or {}).get("file_type", "")).startswith(parts):
                out.append(label)
                break
    return tuple(out)


def filings(t: str, since: datetime) -> list:
    """The stock's 8-Ks, 10-Qs and 10-Ks accepted after `since`, ungraded."""
    cik = F._cik(t)
    if cik is None:
        return []
    r = F._sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
    out = []
    for form, acc, at, items, doc in zip(r["form"], r["accessionNumber"], r["acceptanceDateTime"], r["items"], r["primaryDocument"]):
        if form in ("8-K", *PERIODIC) and at and _utc(at) > since:
            out.append({"cik": cik, "acc": acc, "at": _utc(at), "form": form, "items": [i.strip() for i in (items or "").split(",") if i.strip()],
                        "url": f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}/{doc}"})
    return out


def scan_sec(watch: list, now: float, alert=None, days: int = 90) -> int:
    since, n = datetime.fromtimestamp(now, timezone.utc) - timedelta(days=days), 0
    for t in watch:
        try:
            for f in filings(t, since):
                if f["acc"] in EVENTS:
                    continue
                if f["form"] in PERIODIC:
                    level, typ = grade_periodic(f["form"], text_hits(f["cik"], f["acc"], f["at"], f["form"]))
                    title = f"{f['form']}：{typ}"
                else:
                    hits = () if any(i in SEVERE for i in f["items"]) else text_hits(f["cik"], f["acc"], f["at"])
                    level, typ = grade_8k(f["items"], hits)
                    title = f"8-K：{'、'.join(ITEM.get(i, i) for i in f['items'] if i != '9.01')}"
                n += add({"id": f["acc"], "t": t, "kind": f["form"], "at": f["at"].isoformat(timespec="seconds"), "level": level, "type": typ,
                          "title": title, "url": f["url"], "source": "SEC", "items": f["items"]}, time.time(), alert)
        except (F.SecUnavailable, KeyError, ValueError) as e:
            log.warning("8-K scan %s: %s", t, e)
    return n


def company_names(watch: list) -> dict:
    """Ticker -> English company name from Yahoo's search, remembered in data/news_names.json."""
    import yfinance as yf
    try:
        known = json.loads(NAMES_F.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    new = False
    for t in watch:
        if t not in known:
            try:
                q = [x for x in yf.Search(t, max_results=3, news_count=0).quotes or [] if x.get("symbol") == t]
                known[t], new = (q[0].get("shortname") or q[0].get("longname") if q else None), True
            except Exception as e:  # yfinance raises its own types; the name is asked again next pass
                log.warning("name %s: %s", t, e)
    if new:
        DIR.mkdir(exist_ok=True)
        NAMES_F.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    return known


def headlines(t: str, n: int = 20) -> list:
    import yfinance as yf
    return [x for x in yf.Search(t, max_results=0, news_count=n).news or [] if x.get("title") and x.get("providerPublishTime")]


def scan_news(watch: list, now: float, alert=None) -> int:
    nm, n = company_names(watch), 0
    for t in watch:
        try:
            for x in headlines(t):
                g = grade_news(t, nm.get(t), x, nm)
                if g and x["uuid"] not in EVENTS:
                    n += add({"id": x["uuid"], "t": t, "kind": "news", "at": datetime.fromtimestamp(x["providerPublishTime"], timezone.utc).isoformat(timespec="seconds"),
                              "level": g[0], "type": g[1], "title": x["title"], "url": x.get("link"), "source": x.get("publisher")}, time.time(), alert)
        except Exception as e:  # yfinance raises its own types; one stock's failure must not stop the pass
            log.warning("headline scan %s: %s", t, e)
    return n


def drill(alert) -> dict:
    """A test event through the same path a real severe one takes (record, then push), marked so no page lists it."""
    now = time.time()
    e = {"id": f"test-{int(now * 1000)}", "t": "TEST", "kind": "8-K", "at": datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds"),
         "level": "critical", "type": "推播演練", "title": "這是測試，不是真的事件", "source": "Ora Probata", "test": True}
    add(e, now, alert)
    return EVENTS[e["id"]]


def _loop(name: str, every: float, scan, watch_fn, alert):
    """One source's passes, `every` seconds from start to start. A pass that takes longer than that is said out loud:
    R45 found passes 33 to 38 minutes apart when both sources shared one loop, and nothing showed it."""
    while True:
        t0, st = time.time(), {}
        try:
            st["new"] = scan([t for t in watch_fn() if re.fullmatch(r"[A-Z]{1,5}(-[A-Z])?", t)], t0, alert)
        except Exception as e:  # the loop outlives any one pass
            st["error"] = repr(e)[:200]
            log.warning("%s scan failed: %s", name, e, exc_info=True)
        st["secs"] = round(time.time() - t0, 1)
        SCAN[name] = {"at": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"), "every": every, **st}
        if st["secs"] > every:
            log.warning("%s scan took %.0f s, longer than its %d s interval", name, st["secs"], every)
        time.sleep(max(5.0, every - st["secs"]))


def run(watch_fn, alert):
    """The background loops: 8-Ks every ten minutes, headlines every thirty, each on its own thread so a slow Yahoo
    never delays the SEC."""
    load()
    threading.Thread(target=_loop, args=("news", NEWS_EVERY, scan_news, watch_fn, alert), daemon=True).start()
    _loop("sec", SEC_EVERY, scan_sec, watch_fn, alert)
