"""R45: the gaps R44 left, measured on data the rules were not tuned on. Thresholds, the event list and the sampling
rule were written into research/news_app_measure.md (section 五) before any of this ran. Not investment advice.

  draw       a fresh Yahoo pull (as the app asks: 20 per stock), then 100 ticker-tagged headlines not drawn before,
             seed 45, written unlabelled to r45-holdout.tsv; the first 30 also to r45-user30.tsv for the user

Usage: .venv/bin/python research/r45_gaps.py <mode>"""
import csv
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from ora_probata import news  # noqa: E402

OUT = ROOT / "research" / "review_out"
RAW, HOLD, USER30 = OUT / "r45-yahoo-raw.json", OUT / "r45-holdout.tsv", OUT / "r45-user30.tsv"
# The acceptance events: written from public record before any filing or headline was looked up (section 五).
KNOWN2 = [("BA", "2019-03-13", "FAA 停飛 737 MAX"), ("META", "2018-03-26", "FTC 確認調查劍橋分析資料外洩"), ("GOOGL", "2020-10-20", "司法部提起反壟斷訴訟"),
          ("AMZN", "2023-09-26", "FTC 提起反壟斷訴訟"), ("AAPL", "2024-03-21", "司法部提起反壟斷訴訟"), ("NVDA", "2022-08-31", "揭露美國對中國出口新限制"),
          ("WFC", "2020-02-21", "假帳戶案與司法部、SEC 以 30 億美元和解"), ("GS", "2020-10-22", "1MDB 案和解"), ("JPM", "2020-09-29", "操縱報價案 9.2 億美元和解"),
          ("BAC", "2023-07-11", "CFPB 與 OCC 罰款"), ("C", "2024-07-10", "聯準會與 OCC 再罰 1.36 億美元"), ("TSLA", "2021-08-16", "NHTSA 對 Autopilot 啟動正式調查"),
          ("UBER", "2022-09-15", "內部系統遭駭"), ("MSFT", "2024-01-19", "揭露俄國駭客入侵高層信箱"), ("JNJ", "2021-10-14", "爽身粉責任子公司聲請破產"),
          ("CRWD", "2024-07-19", "更新出錯造成全球當機"), ("COIN", "2023-03-22", "收到 SEC 的 Wells 通知"), ("SMCI", "2024-08-27", "放空機構報告，隔日宣布延遲申報 10-K"),
          ("UNH", "2025-05-14", "報導指司法部刑事調查"), ("T", "2024-07-12", "揭露大規模客戶資料外洩")]


def draw():
    import yfinance as yf
    names = json.loads(news.NAMES_F.read_text(encoding="utf-8"))
    raw = {}
    for t in sorted(names):
        try:
            raw[t] = yf.Search(t, max_results=0, news_count=20).news or []
        except Exception as e:  # recorded, not hidden
            raw[t] = {"error": repr(e)}
        time.sleep(0.3)
    RAW.write_text(json.dumps({"at": time.time(), "news": raw}, ensure_ascii=False))
    seen = set()
    for f in ("r44-sample.tsv", "r44-sample-after.tsv"):
        seen |= {r["title"] for r in csv.DictReader((OUT / f).open(), delimiter="\t")}
    pool = {}
    for t, v in raw.items():
        for x in v if isinstance(v, list) else []:
            if t in (x.get("relatedTickers") or []) and x.get("title") and x["title"] not in seen:
                pool.setdefault((t, x["title"]), [t, x.get("publisher"), x["title"], ",".join(x.get("relatedTickers") or []), ""])
    rows = sorted(pool.values())
    random.Random(45).shuffle(rows)
    for path, part in ((HOLD, rows[:100]), (USER30, [[r[0], r[1], r[2], ""] for r in rows[:30]])):
        with path.open("w", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["t", "publisher", "title", "tagged", "rel"] if path == HOLD else ["代號", "來源", "標題", "rel（1 公司是主角／2 多家並列或只是被提到／0 無關）"])
            w.writerows(part)
    print(f"{len(raw)} stocks, {len(rows)} tagged headlines not drawn before; 100 -> {HOLD.name}, first 30 -> {USER30.name}")


UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"


def yahoo_page(url: str) -> dict:
    """What a Yahoo article page says about itself: its canonical link, the provider and author in its NewsArticle
    data, and the length of the article text."""
    import re
    import urllib.request
    from urllib.parse import urlsplit
    h = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=25).read().decode("utf8", "ignore")
    canon = re.search(r'<link[^>]+rel="canonical"[^>]+href="([^"]+)"', h)
    art = {}
    for j in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', h, re.S):
        try:
            d = json.loads(j)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "NewsArticle":
            art = d
    m = re.search(r'class="[^"]*\b(?:bodyItems-wrapper|body-wrap|atoms-wrapper|article-wrap)[^"]*"(.*?)(?:</article>|<footer)', h, re.S)
    body = " ".join(re.sub(r"<[^>]+>", "", p) for p in re.findall(r"<p[^>]*>(.*?)</p>", m.group(1) if m else "", re.S))
    more = re.search(r'href="(https://[^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*Continue [Rr]eading', h)
    prov = art.get("provider") or {}
    return {"canonical": urlsplit(canon.group(1)).hostname if canon else None, "provider": prov.get("name"),
            "provider_host": (urlsplit(prov.get("url") or "").hostname or "").removeprefix("www.") or None,
            "author": (art.get("author") or {}).get("name") if isinstance(art.get("author"), dict) else None,
            "chars": len(body), "continue": urlsplit(more.group(1)).hostname if more else None}


def canon():
    """Section 五's check on Yahoo-hosted licensed text: 20 Bloomberg and Reuters articles (Associated Press fills the
    list when there are not enough), each page's own statement of where it came from and how much of it is there."""
    raw = json.loads(RAW.read_text())["news"]
    seen = {}
    for v in raw.values():
        for x in v if isinstance(v, list) else []:
            seen.setdefault(x["uuid"], x)
    picks = []
    for pub, n in (("Bloomberg", 10), ("Reuters", 10), ("Associated Press", 20)):
        xs = sorted((x for x in seen.values() if x.get("publisher") == pub), key=lambda x: x["uuid"])
        picks += xs[:min(n, 20 - len(picks))]
    ok = 0
    for x in picks:
        try:
            d = yahoo_page(x["link"])
        except Exception as e:  # a page that cannot be read counts against the criterion
            d = {"error": repr(e)[:60], "chars": 0, "provider": None}
        good = d["chars"] >= 1500 and d.get("provider") == x["publisher"]
        ok += good
        print(f"{'OK ' if good else 'NO '} {x['publisher']:17} chars {d['chars']:5}  provider {d.get('provider')} ({d.get('provider_host')})  author {d.get('author')}  "
              f"canonical {d.get('canonical')}  continue {d.get('continue')}  {x['title'][:50]}")
        time.sleep(0.5)
    print(f"complete (1,500+ characters) and attributed to the publisher in the page's own data: {ok} of {len(picks)}; criterion 18 of 20")


def tiers():
    """Item 11 of every saved report under today's rule (the tier is the URL's host) and under the publisher rule (a
    Yahoo page takes the tier of the provider it names): which events change, and the item's status either way."""
    from datetime import date
    from urllib.parse import urlsplit

    from ora_probata import chat
    T, red = chat.source_tiers(), chat.news_types()
    for f in sorted((chat.DIR / "report").glob("*.json")):
        v = json.loads(f.read_text(encoding="utf-8"))
        m = v.get("model") or {}
        ev = m.get("news_events") or []
        if not ev:
            print(f"{f.name}  rules {v.get('rules')}  no event list: unchanged by either rule")
            continue
        urls = {s["id"]: s.get("url") or "" for s in m.get("sources") or []}
        via = {}
        for k, u in urls.items():
            host = urlsplit(u).hostname or ""
            if host.endswith("finance.yahoo.com"):
                try:
                    d = yahoo_page(u)
                except Exception as e:
                    d = {"provider_host": None, "error": repr(e)[:50]}
                via[k] = d
        others = {}
        for n, ind in (m.get("indicators") or {}).items():
            if int(n) != chat.NEWS:
                for e in ind.get("evidence") or []:
                    if e.get("cite"):
                        others.setdefault(e["cite"], []).append(e.get("fact") or "")
        ref = chat._date((v.get("facts") or {}).get("asof")) or date.today()
        looked = bool((v.get("web") or {}).get("read"))
        out = {}
        for name, u2 in (("host", urls), ("publisher", {k: (f"https://{via[k]['provider_host']}/" if k in via and via[k].get("provider_host") else u) for k, u in urls.items()})):
            out[name] = chat._news_status(ev, u2, others, ref, bool(m.get("news_searched")), looked, red, T)
        (s1, r1, f1), (s2, r2, f2) = out["host"], out["publisher"]
        print(f"{f.name}  rules {v.get('rules')}  events {len(ev)}  item 11 status: host rule {s1}, publisher rule {s2}  red flags {len(f1)} -> {len(f2)}  "
              f"total without item 11 unchanged: {chat.totals(v)['without_news']}")
        for a, b in zip(r1, r2):
            if a["tier"] != b["tier"] or a["counts"] != b["counts"]:
                print(f"   changed: {a['date']} {a['type']} cite {a['cite']} ({via.get(a['cite'], {}).get('provider')})  tier {a['tier']} -> {b['tier']}  {a['why']} -> {b['why']}")


T1_DOMAINS = ("reuters.com", "bloomberg.com", "wsj.com", "cnbc.com", "apnews.com", "nytimes.com", "ft.com", "barrons.com", "theguardian.com")
PUB = {"reuters.com": "Reuters", "bloomberg.com": "Bloomberg", "wsj.com": "The Wall Street Journal", "cnbc.com": "CNBC", "apnews.com": "Associated Press",
       "nytimes.com": "The New York Times", "ft.com": "Financial Times", "barrons.com": "Barrons.com", "theguardian.com": "The Guardian"}


def history(t: str) -> list:
    """Every filing of the stock on data.sec.gov, old pages included: (form, accession, accepted, items)."""
    from ora_probata import fundamentals as F
    cik = F._cik(t)
    sub = F._sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    pages = [sub["filings"]["recent"]] + [F._sec_get(f"https://data.sec.gov/submissions/{f['name']}") for f in sub["filings"].get("files", [])]
    return [(cik, form, acc, news._utc(at), [i.strip() for i in (items or "").split(",") if i.strip()])
            for p in pages for form, acc, at, items in zip(p["form"], p["accessionNumber"], p["acceptanceDateTime"], p["items"]) if at]


def gdelt(names: tuple, start, end) -> list | None:
    """Tier-one headlines that mention the company between two dates, oldest first, from GDELT's article list. One
    name (the first of five letters or more; GDELT rejects short words and long OR lists) and five outlets keep the
    query inside what it accepts. None when GDELT would not answer: that is a failed lookup, not an absent record."""
    import urllib.parse
    import urllib.request
    name = next((n for n in names if len(n) >= 5), names[0])
    q = f'"{name}" sourcelang:english (' + " OR ".join(f"domainis:{d}" for d in T1_DOMAINS[:5]) + ")"
    u = "https://api.gdeltproject.org/api/v2/doc/doc?" + urllib.parse.urlencode(
        {"query": q, "mode": "artlist", "format": "json", "startdatetime": start.strftime("%Y%m%d000000"), "enddatetime": end.strftime("%Y%m%d235959"), "maxrecords": 250, "sort": "dateasc"})
    for wait in (20, 45, 90):  # its stated limit is one request every five seconds; it answers 429 well inside that
        time.sleep(wait)
        try:
            raw = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=60).read().decode("utf8", "ignore")
            if raw.strip().startswith("{"):
                return json.loads(raw).get("articles") or []
            err = "not JSON: " + raw.strip()[:70]
        except Exception as e:
            err = repr(e)[:80]
    print(f"   gdelt gave up on {name}: {err}", flush=True)
    return None


CACHE = OUT / "r45-recall-cache.json"


def recall():
    """Section 五's per-channel recall on the 20 acceptance events: for each channel, whether it holds a record of the
    event at all, and whether today's rules flag it. Lookups are kept in r45-recall-cache.json so a run cut short by the
    network picks up where it stopped; the grading always runs again on the kept lookups."""
    import re
    from datetime import datetime, timedelta, timezone
    names = json.loads(news.NAMES_F.read_text(encoding="utf-8"))
    cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}
    tally, failed = {k: [0, 0] for k in ("8-K", "10-Q/10-K", "news")}, []
    for t, d, what in KNOWN2:
        day = datetime.fromisoformat(d).replace(tzinfo=timezone.utc)
        c = cache.setdefault(f"{t} {d}", {})
        if "k8" not in c:
            fs = history(t)
            k8 = [f for f in fs if f[1] == "8-K" and day - timedelta(days=1) <= f[3] <= day + timedelta(days=5)]
            per = sorted((f for f in fs if f[1] in ("10-Q", "10-K") and day <= f[3] <= day + timedelta(days=100)), key=lambda f: f[3])[:1]
            c["k8"] = [{"items": f[4], "hits": [] if any(i in news.SEVERE for i in f[4]) else list(news.text_hits(f[0], f[2], f[3]))} for f in k8]
            c["per"] = [{"form": f[1], "at": f[3].date().isoformat(), "hits": list(news.text_hits(f[0], f[2], f[3], f[1]))} for f in per]
            CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        alias = news.names(t, names.get(t))
        if c.get("arts") is None:
            c["arts"] = gdelt(alias, day, day + timedelta(days=3))
            CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
        g8 = [news.grade_8k(x["items"], tuple(x["hits"])) for x in c["k8"]]
        heads = [(a["domain"], re.sub(r"\s+([.,:;!?'’])", r"\1", a.get("title") or "")) for a in c["arts"] or []]
        heads = [(dom, ti) for dom, ti in dict.fromkeys(heads) if news.about(t, names.get(t), ti)]
        flagged = [(dom, ti) for dom, ti in heads if (news.grade_news(t, names.get(t), {"publisher": PUB[dom], "title": ti}) or ("", ""))[0] == "critical"]
        if c["arts"] is None:
            failed.append(t)
        for k, have, hit in (("8-K", c["k8"], any(g[0] == "critical" for g in g8)), ("10-Q/10-K", c["per"], any(x["hits"] for x in c["per"])), ("news", heads, bool(flagged))):
            tally[k][0] += bool(have)
            tally[k][1] += bool(have) and hit
        print(f"{t:5} {d} {what}")
        print(f"   8-K: {len(g8)} " + ("; ".join(f"{','.join(x['items'])} -> {g[0]} {g[1]}" for x, g in zip(c["k8"], g8)) or "none"))
        print("   10-Q/10-K: " + ("; ".join(f"{x['form']} {x['at']} -> {'、'.join(x['hits']) or 'no phrase'}" for x in c["per"]) or "none within 100 days"))
        print("   news: " + ("LOOKUP FAILED" if c["arts"] is None else f"{len(heads)} tier-one headlines naming it, {len(flagged)} flagged"
              + (f"; first flag: {flagged[0][0]} | {flagged[0][1][:90]}" if flagged else (f"; e.g. {heads[0][0]} | {heads[0][1][:90]}" if heads else ""))), flush=True)
    for k, (have, hit) in tally.items():
        print(f"{k}: record for {have} of {len(KNOWN2)} events; flagged {hit} of {have}" + (f" ({hit / have:.0%}; threshold 60%)" if have else ""))
    print(f"news lookups that failed (not counted as 'no record'): {failed or 'none'}")


def periodic():
    """How many 10-Q and 10-K filings of the followed stocks in the last 90 days today's phrases hit: above 20% they
    are routine language, not news (section 五)."""
    from ora_probata import fundamentals as F
    from datetime import datetime, timedelta, timezone
    since, n, hit, groups = datetime.now(timezone.utc) - timedelta(days=90), 0, 0, {}
    for t in sorted(json.loads(news.NAMES_F.read_text(encoding="utf-8"))):
        try:
            cik = F._cik(t)
            if cik is None:
                continue
            r = F._sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")["filings"]["recent"]
            for form, acc, at in zip(r["form"], r["accessionNumber"], r["acceptanceDateTime"]):
                if form in ("10-Q", "10-K") and at and news._utc(at) > since:
                    h = news.text_hits(cik, acc, news._utc(at), form)
                    n += 1
                    hit += bool(h)
                    for g in h:
                        groups[g] = groups.get(g, 0) + 1
                    print(f"  {t:6} {form} {at[:10]}  {'、'.join(h) or '-'}", flush=True)
        except Exception as e:
            print(f"  {t}: {repr(e)[:60]}")
    print(f"10-Q/10-K in the last 90 days: {n}; hit by a phrase group: {hit} ({hit / max(n, 1):.0%}; above 20% they are recorded, never pushed); by group {groups}")
def latency():
    """From filing or publication to the moment the app recorded it, for events that appeared after the first scan
    (the backfill is history), and how far apart the scan passes really were."""
    import statistics as st
    from datetime import datetime
    ev = [json.loads(x) for x in (ROOT / "data" / "events.jsonl").read_text().splitlines() if x.strip()]
    ev = [e for e in ev if not e.get("test")]
    first = min(e["seen"] for e in ev)
    mins = lambda e: (datetime.fromisoformat(e["seen"]) - datetime.fromisoformat(e["at"])).total_seconds() / 60  # noqa: E731
    for kind in ("8-K", "news"):
        xs = sorted(mins(e) for e in ev if e["kind"] == kind and e["at"] > first)
        print(f"{kind}: {len(xs)} after the first scan" + (f"; minutes to be seen: min {xs[0]:.1f}, median {st.median(xs):.1f}, max {xs[-1]:.1f}" if xs else ""))
    passes = sorted({e["seen"] for e in ev})
    gaps = [(datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 60 for a, b in zip(passes, passes[1:])]
    print(f"distinct recording times {len(passes)}; minutes between them: " + ", ".join(f"{g:.0f}" for g in gaps[-25:]))


def drill():
    """A push drill against the running server: a marked test event, then ntfy's own record of the message. Reads the
    channel from data/radar.json and never prints it."""
    import urllib.request
    topic = json.loads((ROOT / "data" / "radar.json").read_text()).get("ntfy")
    t0 = time.time()
    req = urllib.request.Request("http://127.0.0.1:8811/api/events/test", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
    e = json.loads(urllib.request.urlopen(req, timeout=20).read())
    t1 = time.time()
    print(f"server recorded the test event {e['id']} and answered in {t1 - t0:.2f} s")
    if not topic:
        print("no ntfy channel is set: nothing to measure on the phone side")
        return
    got = None
    for _ in range(12):
        time.sleep(2.5)
        raw = urllib.request.urlopen(f"https://ntfy.sh/{topic}/json?poll=1&since={int(t0) - 2}", timeout=20).read().decode()
        msgs = [json.loads(x) for x in raw.splitlines() if x.strip()]
        got = next((m for m in msgs if m.get("event") == "message" and "推播演練" in (m.get("title") or "")), None)
        if got:
            break
    if got:
        print(f"ntfy holds the message: its own timestamp is {got['time'] - int(t0)} s after the drill began (whole seconds), "
              f"priority {got.get('priority')}, title '{got.get('title')}'; found by polling {time.time() - t0:.1f} s after the start")
    else:
        print("ntfy did not show the message within 30 s")


def precision(which: str = "dev"):
    """The share of kept headlines whose subject is the company, and how many true subjects the filter drops: on the
    R44 samples the rules were tuned on (dev), or once on the R45 holdout labelled before the rules existed (holdout)."""
    names = json.loads(news.NAMES_F.read_text(encoding="utf-8"))
    rows = []
    for f in (("r44-sample.tsv", "r44-sample-after.tsv") if which == "dev" else ("r45-holdout.tsv",)):
        rows += list(csv.DictReader((OUT / f).open(), delimiter="\t"))
    kept = [r for r in rows if news.about(r["t"], names.get(r["t"]), r["title"], names)]
    ones = [r for r in rows if r["rel"] == "1"]
    k1 = [r for r in kept if r["rel"] == "1"]
    n, k = len(kept), len(k1)
    p, z = k / max(n, 1), 1.96
    lo = (p + z * z / 2 / n - z * ((p * (1 - p) + z * z / 4 / n) / n) ** .5) / (1 + z * z / n) if n else 0
    hi = (p + z * z / 2 / n + z * ((p * (1 - p) + z * z / 4 / n) / n) ** .5) / (1 + z * z / n) if n else 0
    print(f"{which}: {len(rows)} headlines, {len(ones)} with the company as subject; kept {n}, of which subject {k} ({p:.0%}, Wilson 95% {lo:.0%}-{hi:.0%}; threshold 80%); "
          f"true subjects dropped {len(ones) - k} of {len(ones)} ({(len(ones) - k) / max(len(ones), 1):.0%}; threshold 10%)")
    for r in kept:
        if r["rel"] != "1":
            print(f"   kept, not subject ({r['rel']}): {r['t']} | {r['title'][:95]}")
    for r in ones:
        if r not in kept:
            print(f"   DROPPED subject: {r['t']} | {r['title'][:95]}")


def kappa():
    """The user's labels on the first 30 holdout headlines against the labels made before the rules existed."""
    mine = list(csv.DictReader(HOLD.open(), delimiter="\t"))[:30]
    rows = list(csv.reader(USER30.open(), delimiter="\t"))[1:]
    pairs = [(m["rel"], r[3].strip()) for m, r in zip(mine, rows) if len(r) > 3 and r[3].strip() in ("0", "1", "2")]
    if len(pairs) < 20:
        print(f"only {len(pairs)} of 30 rows are labelled 0, 1 or 2 in {USER30.name}: fill the last column first")
        return
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    pe = sum((sum(a == k for a, _ in pairs) / n) * (sum(b == k for _, b in pairs) / n) for k in "012")
    print(f"{n} headlines labelled by both: agreement {po:.0%}, Cohen's kappa {(po - pe) / (1 - pe) if pe < 1 else 1:.2f} (below 0.6 the meaning of 'subject' is not shared)")
    for (a, b), m in zip(pairs, mine):
        if a != b:
            print(f"   mine {a}, yours {b}: {m['t']} | {m['title'][:90]}")


if __name__ == "__main__":
    globals()[sys.argv[1]](*sys.argv[2:])
