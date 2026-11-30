"""R43: is item 11 (新聞與議題) of the growth report measurable and verifiable? Pre-registration and rules in
research/news_item_design.md. Research directions only; nothing here touches a trade signal. Not investment advice.

  events-fetch      every 8-K (item codes, acceptance time) of the stocks in research/data/us.pkl, from data.sec.gov
                    submissions, into research/data/sec_8k.pkl (no email in the User-Agent)
  events            the pre-registered event study: does the direction of company news, read from the day-0 market
                    reaction, predict drift against SPY over the next 5/20/60 sessions?
  cites             every web citation in the saved reports, fetched again: is the source's date, and are the claim's
                    numbers and names, in the page? (www.sec.gov pages are skipped: SEC asks for an email in the
                    User-Agent and this project never sends one)
  overlap           item 11's evidence against the other items' evidence: the same source, and the same fact
  consistency       agreement and Cohen's kappa between the saved runs of the same stock (a test-retest baseline)
  replicate T K     K new runs of stock T on its latest frozen data sheet, saved under research/review_out only (no
                    version is written); spends about K reports of the Claude subscription, so it runs only for a
                    stock the user picks

Usage: python research/r43_news_audit.py <mode> [args]"""
import contextlib
import gzip
import html
import itertools
import io
import json
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from ora_probata import fundamentals as F  # noqa: E402

DATA, OUT = ROOT / "research" / "data", ROOT / "research" / "review_out"
K8 = DATA / "sec_8k.pkl"
NY = ZoneInfo("America/New_York")
START = pd.Timestamp("2004-01-05", tz="UTC")
SIGNED_MIN = 0.02  # |day-0 reaction| that labels an event's direction
WINDOWS = ((0, 5), (0, 20), (0, 60), (20, 80))  # sessions after day 0: (from, to)
DESIGN, HALF, HELD = ("2004-01-01", "2021-12-31"), "2013-01-01", "2022-01-01"
MIN_TYPE = 200  # signed design events an item code needs before it is tested on its own


def fetch():
    """The 8-K list of every stock in us.pkl: one submissions document plus its older pages per company."""
    Y = pd.read_pickle(DATA / "us.pkl")
    rows, missing = [], []
    for t in [t for t in Y if t != "SPY"]:
        try:
            cik = F._cik(t)
        except F.SecUnavailable as e:
            missing.append((t, str(e)))
            continue
        if cik is None:
            missing.append((t, "no CIK"))
            continue
        try:
            sub = F._sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
            pages = [sub["filings"]["recent"]] + [F._sec_get(f"https://data.sec.gov/submissions/{f['name']}") for f in sub["filings"].get("files", [])]
        except (F.SecUnavailable, KeyError) as e:
            missing.append((t, str(e)))
            continue
        for p in pages:
            for form, acc, items in zip(p["form"], p["acceptanceDateTime"], p["items"]):
                if form == "8-K" and acc:
                    rows.append({"t": t, "cik": cik, "accepted": pd.Timestamp(acc).tz_convert("UTC") if pd.Timestamp(acc).tzinfo else pd.Timestamp(acc, tz="UTC"), "items": items or ""})
        print(f"{t:6} CIK {cik:>8}  8-K so far {len(rows)}", flush=True)
    df = pd.DataFrame(rows).drop_duplicates()
    df.to_pickle(K8)
    print(f"saved {len(df)} 8-Ks of {df.t.nunique()} stocks to {K8.relative_to(ROOT)}; missing {missing}")


def clustered_t(x: np.ndarray, groups: np.ndarray) -> tuple:
    """Mean and its CR1 t-statistic with clusters (the calendar month of day 0)."""
    m = x.mean()
    sums = pd.Series(x - m).groupby(groups).sum().to_numpy()
    g, n = len(sums), len(x)
    var = g / (g - 1) * (sums ** 2).sum() / n ** 2 if g > 1 else np.nan
    return m, m / np.sqrt(var) if var and var > 0 else np.nan


def table() -> pd.DataFrame:
    """One row per (8-K, item code): day 0, the day-0 reaction against SPY and the drift windows."""
    Y = pd.read_pickle(DATA / "us.pkl")
    ev = pd.read_pickle(K8)
    ev = ev[ev.accepted >= START]
    spy = Y["SPY"]["Close"].dropna()
    out = []
    for t, g in ev.groupby("t"):
        if t not in Y:
            continue
        px = Y[t]["Close"].dropna()
        idx = px.index.intersection(spy.index)
        if len(idx) < 100:
            continue
        p, s = px.loc[idx].to_numpy(), spy.loc[idx].to_numpy()
        close_utc = (pd.DatetimeIndex(idx).tz_localize(NY) + pd.Timedelta(hours=16)).tz_convert("UTC")
        for _, e in g.iterrows():
            i = int(close_utc.searchsorted(e.accepted, side="right"))  # the first close after the acceptance
            if i < 1 or i >= len(idx):
                continue
            r0 = (p[i] / p[i - 1] - 1) - (s[i] / s[i - 1] - 1)
            rec = {"t": t, "day0": idx[i], "r0": r0}
            for a, b in WINDOWS:
                rec[f"d{a}_{b}"] = (p[i + b] / p[i + a] - 1) - (s[i + b] / s[i + a] - 1) if i + b < len(idx) else np.nan
            for code in [c.strip() for c in e["items"].split(",") if c.strip() and c.strip() != "9.01"]:
                out.append({**rec, "item": code})
    return pd.DataFrame(out)


def verdict(d: pd.DataFrame, col: str) -> dict:
    """The pre-registered test on one set of signed events at one window."""
    d = d[d[col].notna()]
    x = np.sign(d.r0.to_numpy()) * d[col].to_numpy()
    month = d.day0.dt.strftime("%Y-%m").to_numpy()
    res = {}
    for name, mask in (("design", (d.day0 >= DESIGN[0]) & (d.day0 <= DESIGN[1])), ("half1", (d.day0 >= DESIGN[0]) & (d.day0 < HALF)),
                       ("half2", (d.day0 >= HALF) & (d.day0 <= DESIGN[1])), ("held", d.day0 >= HELD)):
        mk = mask.to_numpy()
        res[name] = (int(mk.sum()), *clustered_t(x[mk], month[mk])) if mk.sum() > 2 else (int(mk.sum()), np.nan, np.nan)
    ok = (res["design"][2] >= 2.0 and res["design"][1] > 0 and res["half1"][1] > 0 and res["half2"][1] > 0
          and res["held"][1] > 0 and res["held"][2] >= 1.0)
    rev = res["design"][2] <= -2.0
    return {**res, "met": bool(ok), "reversal": bool(rev)}


def study():
    tab = table()
    first = tab.drop_duplicates(["t", "day0"])  # one row per filing day for the pooled test (a filing with two items counts once)
    signed = first[first.r0.abs() >= SIGNED_MIN]
    lines = [f"$ r43_news_audit.py events  ({datetime.now():%Y-%m-%d %H:%M} {time.strftime('%Z')}; pre-registration in research/news_item_design.md)",
             f"8-K filing days {len(first)} of {first.t.nunique()} stocks, {first.day0.min():%Y-%m} to {first.day0.max():%Y-%m}; "
             f"signed (|day-0 reaction vs SPY| >= {SIGNED_MIN:.0%}): {len(signed)} ({len(signed) / len(first):.0%})",
             "signed drift = sign(day-0 reaction) x (stock - SPY) from the day-0 close; t clustered by month; positive = continuation", ""]
    fmt = lambda r: f"n {r[0]:>5}  mean {r[1]:+.4f}  t {r[2]:+.2f}" if r[0] > 2 else f"n {r[0]:>5}"  # noqa: E731
    met_any = False
    for a, b in WINDOWS:
        v = verdict(signed, f"d{a}_{b}")
        met_any |= v["met"] and (a, b) in ((0, 20), (0, 60))
        lines += [f"ALL  +{a}..+{b}: design {fmt(v['design'])} | half1 {fmt(v['half1'])} | half2 {fmt(v['half2'])} | held {fmt(v['held'])}"
                  f"  -> {'MET' if v['met'] else 'not met'}{' (reversal)' if v['reversal'] else ''}"]
    lines += ["", f"per item code (signed design events >= {MIN_TYPE}):"]
    sig_items = tab[tab.r0.abs() >= SIGNED_MIN]
    for code, g in sig_items.groupby("item"):
        n_design = int(((g.day0 >= DESIGN[0]) & (g.day0 <= DESIGN[1])).sum())
        if n_design < MIN_TYPE:
            lines.append(f"  {code:>5}: {n_design} signed design events, too few")
            continue
        for col in ("d0_20", "d0_60"):
            v = verdict(g, col)
            lines.append(f"  {code:>5} {col}: design {fmt(v['design'])} | half1 {fmt(v['half1'])} | half2 {fmt(v['half2'])} | held {fmt(v['held'])}"
                         f"  -> {'MET' if v['met'] else 'not met'}{' (REVERSAL: context only)' if v['reversal'] else ''}")
    lines += ["", f"VERDICT: {'news direction carries information (item 11 stays scored)' if met_any else 'criterion not met: item 11 becomes a reference field'}",
              "Survivors only (names listed today): severe-event drift is understated."]
    text = "\n".join(lines)
    print(text)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"r43-events-{datetime.now():%Y%m%d-%H%M%S}.txt").write_text(text + "\n", encoding="utf-8")


REPORTS = ROOT / "data" / "ai_chat" / "report"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
NOT_NAMES = {"GAAP", "EPS", "FCF", "YoY", "QoQ", "CFO", "RPO", "ADR", "ETF", "TTM", "NTM", "FY", "FQ", "USD", "TWD", "EUR", "JPY", "SEC", "Form", "The"}  # currencies print as symbols


def versions() -> list:
    out = []
    for f in sorted(REPORTS.glob("*.json")):
        try:
            out.append({**json.loads(f.read_text(encoding="utf-8")), "_file": f.name})
        except (OSError, ValueError):
            continue
    return out


def page(url: str) -> tuple:
    """(raw html, plain text) of a page fetched now, or (None, the reason)."""
    if re.match(r"https?://(www\.)?sec\.gov/", url):
        return None, "www.sec.gov 要求 User-Agent 附 email（本專案不送 email），未重新抓取"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en,zh-TW;q=0.8"})
        with urllib.request.urlopen(req, timeout=25) as r:
            body = r.read(4_000_000)
    except Exception as e:  # any network or HTTP failure is a reason to report, not a crash
        return None, f"抓取失敗（{e.__class__.__name__}: {str(e)[:80]}）"
    raw = (gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body).decode("utf-8", "replace")
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", " ", raw)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", text))
    return raw, re.sub(r"\s+", " ", text)


def date_forms(d: str) -> list:
    """The ways a page may print 2026-11-06."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", d or "")
    if not m:
        return []
    y, mo, da = int(m[1]), int(m[2]), int(m[3])
    name, short = MONTHS[mo - 1], MONTHS[mo - 1][:3]
    return [f"{y}-{mo:02d}-{da:02d}", f"{y}/{mo:02d}/{da:02d}", f"{y}/{mo}/{da}", f"{mo:02d}/{da:02d}/{y}", f"{mo}/{da}/{y}", f"{y}年{mo}月{da}日",
            f"{name} {da}, {y}", f"{short} {da}, {y}", f"{short}. {da}, {y}", f"{da} {name} {y}", f"{da} {short} {y}", f"{name} {da} {y}"]


def anchors(fact: str) -> tuple:
    """The checkable parts of a claim: its numbers (億 and 萬 also as billions and millions) and its Latin names."""
    nums = []
    fact = re.sub(r"\d{4}\s*[-/年.]\s*\d{1,2}\s*[-/月.]\s*\d{1,2}\s*日?|\d{1,2}\s*月\s*\d{1,2}\s*日|(?<!\d)\d{1,2}[-/]\d{1,2}(?![\d.])|\d{1,2}\s*月", " ", fact)  # dates are checked apart
    for m in re.finditer(r"(?<![A-Za-z\d.])(\d[\d,]*(?:\.\d+)?)\s*(億|萬|兆|%|％)?", fact):  # not the 27 of FY27
        v, unit = m[1].replace(",", ""), m[2]
        if len(v.replace(".", "")) < 2:
            continue  # single digits match anything
        alts = {v}
        f = float(v)
        if unit == "億":
            alts |= {f"{f / 10:g}", f"{f / 10:.1f}"}  # 615 億 = 61.5 billion
        elif unit == "萬":
            alts |= {f"{f * 10:g}", f"{f / 100:g}"}
        nums.append(sorted(alts))
    names = [w for w in re.findall(r"[A-Z][A-Za-z0-9&\-]{2,}", fact) if w not in NOT_NAMES and not re.match(r"^(FQ|FY|Q)\d", w)]
    return nums, sorted(set(names))


def check_claim(fact: str, date: str, raw: str, text: str) -> tuple:
    nums, names = anchors(fact)
    low = text.lower()
    date_ok = any(x in raw or x in text for x in date_forms(date)) if date else None
    n_ok = [any(a in text for a in alts) for alts in nums]
    m_ok = [w.lower() in low for w in names]
    found, total = sum(n_ok) + sum(m_ok), len(n_ok) + len(m_ok)
    verdict = ("只有日期可查" if total == 0 else "全部找到" if found == total else "部分找到" if found else "都找不到")
    return verdict, date_ok, f"{found}/{total}", [a[0] for a, ok in zip(nums, n_ok) if not ok] + [w for w, ok in zip(names, m_ok) if not ok]


def cites():
    rows, pages = [], {}
    for v in versions():
        src = {x["id"]: x for x in v["model"].get("sources", [])}
        claims = [(int(k), e) for k, ind in sorted(v["model"]["indicators"].items(), key=lambda kv: int(kv[0])) for e in ind.get("evidence", [])]
        claims += [(11, {"cite": e.get("cite"), "fact": e.get("what")}) for e in v["model"].get("news_events", []) if not e.get("counts")]  # rules 4: listed, not counted
        for k, e in claims:
            if True:
                c = e.get("cite")
                if not c or c not in src or not src[c].get("url"):
                    continue
                url = src[c]["url"]
                if url not in pages:
                    pages[url] = page(url)
                    time.sleep(0.5)
                raw, text = pages[url]
                if raw is None:
                    rows.append((v["t"], v.get("rules"), k, c, "無法重新取得", None, "-", text, url))
                    continue
                verdict, date_ok, frac, missing = check_claim(e.get("fact") or "", src[c].get("date") or "", raw, text)
                rows.append((v["t"], v.get("rules"), k, c, verdict, date_ok, frac, "、".join(missing), url))
    from collections import Counter
    by = Counter(r[4] for r in rows)
    reach = [r for r in rows if r[4] != "無法重新取得"]
    bad = [r for r in reach if r[4] in ("部分找到", "都找不到")]
    date_bad = [r for r in reach if r[5] is False]
    lines = [f"$ r43_news_audit.py cites  ({datetime.now():%Y-%m-%d %H:%M}); {len(rows)} cited claims in {len(versions())} versions, {len(pages)} distinct pages",
             f"outcome: {dict(by)}",
             f"reachable claims {len(reach)}: anchors missing in {len(bad)} ({len(bad) / max(len(reach), 1):.0%}); source date not on the page in {len(date_bad)} ({len(date_bad) / max(len(reach), 1):.0%})",
             f"item 11 claims: {sum(r[2] == 11 for r in rows)}, of which reachable {sum(r[2] == 11 for r in reach)}, anchors missing {sum(r[2] == 11 for r in bad)}", ""]
    for r in rows:
        lines.append(f"{r[0]:5} rules {r[1]} item {r[2]:>2} {r[3]:>3} {r[4]:<8} date {'' if r[5] is None else 'ok' if r[5] else 'MISSING':7} anchors {r[6]:>5}  {r[7][:90]}  {r[8][:70]}")
    text = "\n".join(lines)
    print(text)
    (OUT / f"r43-cites-{datetime.now():%Y%m%d-%H%M%S}.txt").write_text(text + "\n", encoding="utf-8")


def bigrams(s: str) -> set:
    t = re.sub(r"\s+", "", s or "")
    return {t[i:i + 2] for i in range(len(t) - 1)}


def overlap():
    lines = [f"$ r43_news_audit.py overlap  ({datetime.now():%Y-%m-%d %H:%M})"]
    for v in versions():
        ind = v["model"]["indicators"]
        if "11" not in ind:
            continue
        lines.append(f"{v['t']} {v['stamp']} (rules {v.get('rules')}): item 11 {ind['11']['status']}")
        shared = same = 0
        for e in ind["11"]["evidence"]:
            c = e.get("cite")
            others = [(k, o) for k, x in ind.items() if k != "11" for o in x["evidence"] if c and o.get("cite") == c]
            nums = {a[0] for a in anchors(e.get("fact") or "")[0]}
            hits = []
            for k, o in others:
                jac = len(bigrams(e["fact"]) & bigrams(o["fact"])) / max(len(bigrams(e["fact"]) | bigrams(o["fact"])), 1)
                common = nums & {a[0] for a in anchors(o.get("fact") or "")[0]}
                hits.append((k, round(jac, 2), sorted(common), jac >= 0.25 or bool(common)))
            shared += bool(others)
            same += any(h[3] for h in hits)
            lines.append(f"  {c or '(ref)':>5} {e.get('fact', '')[:70]}")
            for k, jac, common, s_ in hits:
                lines.append(f"        also item {k:>2}: {'SAME FACT' if s_ else 'other fact':10} bigram Jaccard {jac}, shared numbers {common}")
        n = len(ind["11"]["evidence"])
        lines.append(f"  item 11 evidence {n}: sharing a source with another item {shared}, the same fact {same}")
    text = "\n".join(lines)
    print(text)
    (OUT / f"r43-overlap-{datetime.now():%Y%m%d-%H%M%S}.txt").write_text(text + "\n", encoding="utf-8")


def kappa(a: list, b: list) -> float:
    """Cohen's kappa of two equal-length label lists; 1.0 when both agree everywhere."""
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    cats = set(a) | set(b)
    pe = sum((a.count(c) / n) * (b.count(c) / n) for c in cats)
    return 1.0 if po == 1 else (po - pe) / (1 - pe) if pe < 1 else float("nan")


def agreement(runs: list, label: str) -> list:
    """Pairwise agreement and kappa over the items every run has, item 11 apart from items 1-10."""
    lines = []
    for scope, keep in (("items 1-10", lambda k: int(k) <= 10), ("item 11", lambda k: int(k) == 11)):
        pairs = []
        for (i, a), (j, b) in itertools.combinations(enumerate(runs), 2):
            ks = sorted((set(a) & set(b)), key=int)
            ks = [k for k in ks if keep(k)]
            if ks:
                la, lb = [a[k] for k in ks], [b[k] for k in ks]
                pairs.append((sum(x == y for x, y in zip(la, lb)) / len(ks), kappa(la, lb), len(ks)))
        if pairs:
            lines.append(f"  {label} {scope}: {len(pairs)} run pairs, agreement {np.mean([p[0] for p in pairs]):.0%}, "
                         f"Cohen's kappa {np.nanmean([p[1] for p in pairs]):.2f} (items per pair {pairs[0][2]})")
        else:
            lines.append(f"  {label} {scope}: fewer than two runs with these items")
    return lines


def consistency():
    lines = [f"$ r43_news_audit.py consistency  ({datetime.now():%Y-%m-%d %H:%M}); saved runs of the same stock (rules and days may differ, so this is loose)"]
    by = {}
    for v in versions():
        by.setdefault(v["t"], []).append({k: x["status"] for k, x in v["model"]["indicators"].items()})
    for t, runs in sorted(by.items()):
        lines.append(f"{t}: {len(runs)} runs")
        lines += agreement(runs, t)
    text = "\n".join(lines)
    print(text)
    (OUT / f"r43-consistency-{datetime.now():%Y%m%d-%H%M%S}.txt").write_text(text + "\n", encoding="utf-8")


def replicate(t: str, k: int):
    """K runs on the latest version's frozen sheet; no version is written. Each run checks the usage guard first."""
    from ora_probata import chat as CH
    vs = [v for v in versions() if v["t"] == t.upper()]
    if not vs:
        sys.exit(f"{t} 還沒有成長股報告，先在頁面產生一份")
    f = vs[-1]["facts"]
    text, names, types = CH.method(CH.REPORT_METHOD), CH.indicators(), CH.news_types()
    runs, out = [], []
    for i in range(k):
        if why := CH._over_budget():
            print(f"stopped before run {i + 1}: {why}")
            break
        job = CH.Job(t.upper())
        t0 = time.monotonic()
        res, web = CH._report_call(job, f, f"{CH.REPORT_SYSTEM}\n\n{text}", CH._report_schema(names, types), None)
        model, _, checks = CH._check_report(res["structured_output"], names, f, web, types)
        st = {kk: x["status"] for kk, x in model["indicators"].items()}
        runs.append(st)
        out.append({"statuses": st, "item11": model["indicators"].get("11"), "news_events": model.get("news_events"), "checks": checks,
                    "secs": round(time.monotonic() - t0), "cost_usd": res.get("total_cost_usd"), "turns": res.get("num_turns")})
        print(f"run {i + 1}: {''.join(st[kk] for kk in sorted(st, key=int))}  {out[-1]['secs']} s  {out[-1]['cost_usd']} USD", flush=True)
    lines = [f"$ r43_news_audit.py replicate {t} {k}  ({datetime.now():%Y-%m-%d %H:%M}); frozen sheet of {vs[-1]['stamp']}, rules {CH.RULES_VERSION}"]
    lines += agreement(runs, t.upper())
    print("\n".join(lines))
    stamp = f"{datetime.now():%Y%m%d-%H%M%S}"
    (OUT / f"r43-replicate-{t.upper()}-{stamp}.json").write_text(json.dumps({"summary": lines, "runs": out}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "events-fetch":
        fetch()
    elif mode == "events":
        with contextlib.redirect_stderr(io.StringIO()):
            study()
    elif mode in ("cites", "overlap", "consistency"):
        OUT.mkdir(parents=True, exist_ok=True)
        {"cites": cites, "overlap": overlap, "consistency": consistency}[mode]()
    elif mode == "replicate" and len(sys.argv) == 4:
        replicate(sys.argv[2], int(sys.argv[3]))
    else:
        print(__doc__)
