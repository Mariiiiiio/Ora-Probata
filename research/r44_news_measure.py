"""R44: where the news feature stands, measured from raw data before any change (2026-11-10). Read-only on the app.
Not investment advice.

  pull       Yahoo's search news for every stock in sec_8k.pkl, as the app asks (12) and as deep as Yahoo answers (40),
             raw JSON saved to research/review_out/r44-yahoo-raw.json; refreshes sec_8k.pkl first (r43 events-fetch)
  latency    8-Ks of the last 90 days against Yahoo's window: how many can Yahoo still show at all, and for those it
             can, the headlines after the acceptance time (written to r44-latency-cands.tsv for a hand label)
  sample     50 headlines the app would show (tagged with the ticker, top 8 of 12), seeded, written to
             r44-sample.tsv with an empty `rel` column; with labels filled in it prints precision and the duplicate rate
  unread     item 11 events of the saved reports that the report could not use, by reason and host
  redflags   severe 8-K item codes (1.03 2.04 3.01 4.01 4.02) in the universe and a hand list of known severe events:
             which an item-code reader would catch
  attrib     one-day drops over 2.5 ATR (the radar's `news` rule): the share with a same-session 8-K or earnings date

Usage: .venv/bin/python research/r44_news_measure.py <mode>"""
import csv
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research"))
from ora_probata import plans  # noqa: E402
import r43_news_audit as R43  # noqa: E402

OUT = ROOT / "research" / "review_out"
RAW, CANDS, SAMPLE = OUT / "r44-yahoo-raw.json", OUT / "r44-latency-cands.tsv", OUT / "r44-sample.tsv"
NOW = pd.Timestamp.now(tz="UTC")
SEVERE = {"1.03": "破產", "2.04": "債務加速到期／違約觸發", "3.01": "下市或不符上市標準通知", "4.01": "更換簽證會計師", "4.02": "先前財報不可信賴（重編）"}
# Known severe events of universe names, from public record, written before the 8-K list was looked at for them.
KNOWN = [("SMCI", "2024-10-30", "審計師 EY 辭任"), ("SMCI", "2024-09-18", "延遲申報 10-K，Nasdaq 不合規通知"),
         ("BA", "2024-01-08", "737 MAX 9 門塞事故後 FAA 停飛與調查"), ("WFC", "2016-09-08", "假帳戶案 CFPB 罰款"),
         ("WFC", "2018-02-02", "聯準會資產上限處分"), ("META", "2019-07-24", "FTC 50 億美元和解"),
         ("COIN", "2023-06-06", "SEC 起訴 Coinbase"), ("NIO", "2022-06-28", "放空報告指控營收灌水"),
         ("LCID", "2021-12-06", "SEC 傳票（SPAC 合併調查）"), ("GE", "2018-01-24", "SEC 調查保險準備金與會計"),
         ("C", "2020-10-07", "聯準會與 OCC 同意令與 4 億美元罰款"), ("UNH", "2024-02-22", "Change Healthcare 遭駭揭露"),
         ("UNH", "2025-05-13", "執行長離任並撤回財測"), ("INTC", "2024-08-01", "暫停股利與大幅裁員"),
         ("TSLA", "2018-09-27", "SEC 起訴馬斯克（funding secured）"), ("HOOD", "2020-12-17", "SEC 6500 萬美元和解"),
         ("PYPL", "2021-07-29", "SEC 與 CFPB 調查揭露"), ("BABA", "2021-04-10", "中國反壟斷罰款 182 億人民幣")]


def k8() -> pd.DataFrame:
    return pd.read_pickle(R43.K8)


def pull():
    import yfinance as yf
    R43.fetch()
    raw = {}
    for t in sorted(k8().t.unique()):
        raw[t] = {}
        for n in (12, 40):
            try:
                raw[t][str(n)] = yf.Search(t, max_results=0, news_count=n).news or []
            except Exception as e:  # recorded: a silent empty list is how the panel vanished on 11-09
                raw[t][str(n)] = {"error": repr(e)}
            time.sleep(0.3)
        print(t, *(len(v) if isinstance(v, list) else "ERR" for v in raw[t].values()), flush=True)
    RAW.write_text(json.dumps({"at": NOW.isoformat(), "news": raw}, ensure_ascii=False))
    print("saved", RAW.relative_to(ROOT))


def raw() -> tuple:
    d = json.loads(RAW.read_text())
    return pd.Timestamp(d["at"]), d["news"]


def shown(t: str, news: list) -> list:
    """What fundamentals._news keeps of a 12-item answer."""
    out = [x for x in news if t in (x.get("relatedTickers") or []) and x.get("title")]
    return sorted(out, key=lambda x: x.get("providerPublishTime") or 0, reverse=True)[:8]


def latency():
    at, news = raw()
    ev = k8()
    ev = ev[ev.accepted >= at - pd.Timedelta(days=90)]
    print(f"Yahoo pulled {at:%Y-%m-%d %H:%M} UTC. 8-Ks accepted in the 90 days before: {len(ev)} of {ev.t.nunique()} stocks")
    depth, errs, rows = {}, [], []
    for t, v in news.items():
        if not isinstance(v["40"], list):
            errs.append(t)
            continue
        ts = [x["providerPublishTime"] for x in v["40"] if x.get("providerPublishTime")]
        if ts:
            depth[t] = (at - pd.Timestamp(min(ts), unit="s", tz="UTC")).total_seconds() / 86400
    d = pd.Series(depth)
    print(f"depth of Yahoo's deepest answer (40 items), days back, {len(d)} stocks: median {d.median():.1f}, p10 {d.quantile(.1):.1f}, "
          f"p90 {d.quantile(.9):.1f}, max {d.max():.1f}; errors {errs}")
    app = pd.Series({t: (at - pd.Timestamp(min(x["providerPublishTime"] for x in s), unit="s", tz="UTC")).total_seconds() / 86400
                     for t, v in news.items() if isinstance(v["12"], list) and (s := shown(t, v["12"]))})
    print(f"depth of what the app shows (tagged, top 8 of 12), {len(app)} stocks: median {app.median():.1f} days, p90 {app.quantile(.9):.1f}; "
          f"stocks with nothing to show: {sorted(set(news) - set(app.index))}")
    for _, e in ev.iterrows():
        age = (at - e.accepted).total_seconds() / 86400
        inside = e.t in depth and age <= depth[e.t]
        if inside:
            after = sorted((x for x in news[e.t]["40"] if x["providerPublishTime"] >= e.accepted.timestamp()), key=lambda x: x["providerPublishTime"])
            for x in after[:6]:
                rows.append([e.t, e.accepted.strftime("%Y-%m-%d %H:%M"), e["items"], f"{(x['providerPublishTime'] - e.accepted.timestamp()) / 3600:.1f}",
                             "Y" if e.t in (x.get("relatedTickers") or []) else "n", x.get("publisher"), x.get("title"), ""])
        ev.loc[_, "inside"] = inside
    print(f"8-Ks still inside Yahoo's 40-item window: {int(ev.inside.sum())} of {len(ev)} ({ev.inside.mean():.1%}); "
          f"inside the app's window: {int(sum((at - e.accepted).total_seconds() / 86400 <= app.get(e.t, -1) for _, e in ev.iterrows()))}")
    with CANDS.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["t", "accepted_utc", "items", "hours_after", "tagged", "publisher", "title", "about_8k"])
        w.writerows(rows)
    print(f"{len(rows)} candidate headlines after the in-window 8-Ks -> {CANDS.relative_to(ROOT)} (label about_8k by hand)")
    if any(r[-1] for r in rows):
        return
    lab = [r for r in csv.DictReader(CANDS.open(), delimiter="\t")] if CANDS.exists() else []
    _ = lab


def norm(s: str) -> set:
    return set(re.findall(r"[a-z0-9]+", s.lower())) - {"the", "a", "an", "to", "of", "in", "on", "for", "and", "is", "as", "at", "stock", "stocks", "s"}


def sample():
    at, news = raw()
    pool, dup_all, dup_n, kept, got = [], 0, 0, 0, 0
    for t, v in news.items():
        if not isinstance(v["12"], list):
            continue
        got += len(v["12"])
        s = shown(t, v["12"])
        kept += len(s)
        for i, x in enumerate(s):
            near = any(len(norm(x["title"]) & norm(y["title"])) / max(len(norm(x["title"]) | norm(y["title"])), 1) >= 0.6 for y in s[:i])
            dup_n += near
            dup_all += 1
            pool.append([t, pd.Timestamp(x["providerPublishTime"], unit="s").strftime("%m-%d %H:%M"), x.get("publisher"), x["title"], x.get("link"), ""])
    print(f"Yahoo answered {got} items for {len(news)} stocks; the ticker-tag filter and the top-8 cut keep {kept} ({kept / got:.0%})")
    print(f"near-duplicate titles inside one stock's list (word overlap >= 0.6): {dup_n} of {dup_all} ({dup_n / dup_all:.1%})")
    by_pub = Counter(r[2] for r in pool)
    print("publishers of what the app shows:", ", ".join(f"{k} {v}" for k, v in by_pub.most_common(12)))
    if SAMPLE.exists():
        rows = list(csv.DictReader(SAMPLE.open(), delimiter="\t"))
        lab = [r for r in rows if r["rel"]]
        if lab:
            c = Counter(r["rel"] for r in lab)
            n, k = len(lab), c["1"]
            p = k / n
            z = 1.96
            lo = (p + z * z / 2 / n - z * ((p * (1 - p) + z * z / 4 / n) / n) ** .5) / (1 + z * z / n)
            hi = (p + z * z / 2 / n + z * ((p * (1 - p) + z * z / 4 / n) / n) ** .5) / (1 + z * z / n)
            print(f"hand labels: {dict(c)} of {n}; about the company (rel=1) {p:.0%}, Wilson 95% {lo:.0%}-{hi:.0%}")
            for key in ("2", "0"):
                print(f"  rel={key}:", "; ".join(f"{r['t']}: {r['title'][:60]}" for r in lab if r["rel"] == key))
        return
    random.Random(44).shuffle(pool)
    with SAMPLE.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["t", "time", "publisher", "title", "url", "rel"])
        w.writerows(pool[:50])
    print(f"50 of {len(pool)} -> {SAMPLE.relative_to(ROOT)}; fill rel: 1 the company is the subject, 2 named among several, 0 not about it")


def unread():
    from ora_probata import chat
    tiers = chat.source_tiers()
    n = 0
    for v in R43.versions():
        m = v.get("model") or {}
        ev = m.get("news_events") or []
        if not ev:
            continue
        urls = {s.get("id"): s.get("url") for s in m.get("sources") or [] if isinstance(s, dict)}
        print(f"{v['_file']}  rules {v.get('rules')}  events {len(ev)}  web read {len((v.get('web') or {}).get('read') or [])} searched {(v.get('web') or {}).get('searched')}")
        for e in ev:
            n += 1
            u = urls.get(e.get("cite"), "")
            print(f"   {e.get('date')} {e.get('type')} cite={e.get('cite') or '-'} host={urlsplit(u).hostname or '-'} tier={chat.tier_of(u, tiers) if u else '線索'} "
                  f"reflected={e.get('reflected')}  {str(e.get('what'))[:50]}")
        print("   查證範圍:", (m.get("news_searched") or "")[:300])
    print(f"{n} item 11 events in the saved reports")


def redflags():
    ev = k8()
    px = pd.read_pickle(R43.DATA / "us.pkl")
    sev = ev[ev["items"].apply(lambda s: any(c.strip() in SEVERE for c in s.split(",")))]
    print(f"8-Ks {len(ev)} of {ev.t.nunique()} stocks since {ev.accepted.min():%Y-%m}; with a severe item code: {len(sev)}")
    for code, name in SEVERE.items():
        g = ev[ev["items"].apply(lambda s: code in [c.strip() for c in s.split(",")])]
        print(f"  {code} {name}: {len(g)} filings, {g.t.nunique()} stocks; last 3 years {int((g.accepted >= NOW - pd.Timedelta(days=1095)).sum())}")
    print("\nknown severe events (public record) against the 8-K list, window -1..+4 calendar days:")
    hit = 0
    for t, d, what in KNOWN:
        day = pd.Timestamp(d, tz="UTC")
        g = ev[(ev.t == t) & (ev.accepted >= day - pd.Timedelta(days=1)) & (ev.accepted <= day + pd.Timedelta(days=5))]
        codes = sorted({c.strip() for s in g["items"] for c in s.split(",") if c.strip() and c.strip() != "9.01"})
        caught = any(c in SEVERE for c in codes)
        hit += caught
        c = px[t]["Close"].dropna() if t in px else None
        i = c.index.searchsorted(pd.Timestamp(d)) if c is not None else None
        r = f"{c.iloc[min(i + 1, len(c) - 1)] / c.iloc[i - 1] - 1:+.1%}" if c is not None and 0 < i < len(c) else "n/a"
        print(f"  {t:5} {d} {what}: 8-K {len(g)} items {codes or '-'}  severe-code {'YES' if caught else 'no'}  2-session move {r}")
    print(f"an item-code reader catches {hit} of {len(KNOWN)}; any 8-K at all in the window: "
          f"{sum(len(ev[(ev.t == t) & (ev.accepted >= pd.Timestamp(d, tz='UTC') - pd.Timedelta(days=1)) & (ev.accepted <= pd.Timestamp(d, tz='UTC') + pd.Timedelta(days=5))]) > 0 for t, d, _ in KNOWN)}")


def attrib():
    px = pd.read_pickle(R43.DATA / "us.pkl")
    ern = pd.read_pickle(R43.DATA / "earnings.pkl")
    ev = k8()
    rows = []
    for t, g in ev.groupby("t"):
        f = px[t].dropna(subset=["Close"])
        c = f.Close
        a = plans._atr_series(f) if "_atr_series" in dir(plans) else None
        drop = (c - c.shift(1)) < -2.5 * a.shift(1)
        above, r2 = c > c.rolling(200).mean(), plans.rsi(c, 2)
        trig = above & (r2 < 10)
        trig = trig & ~trig.shift(1, fill_value=False)
        close_utc = (pd.DatetimeIndex(c.index).tz_localize(R43.NY) + pd.Timedelta(hours=16)).tz_convert("UTC")
        day0 = {}
        for _, e in g.iterrows():
            i = int(close_utc.searchsorted(e.accepted, side="right"))
            if i < len(c):
                day0.setdefault(c.index[i], set()).update(x.strip() for x in e["items"].split(",") if x.strip() and x.strip() != "9.01")
        ed = set()
        if t in ern and ern[t] is not None and len(ern[t]):
            for x in pd.DatetimeIndex(ern[t].index).tz_convert(R43.NY):
                j = int(c.index.searchsorted(x.normalize().tz_localize(None), side="left" if x.hour < 16 else "right"))
                if j < len(c):
                    ed.add(c.index[j])
        first = g.accepted.min().tz_convert(None)
        for d in c.index[drop.fillna(False).to_numpy() & (c.index >= max(first, pd.Timestamp("2004-01-05")))]:
            codes = day0.get(d, set())
            rows.append({"t": t, "d": d, "radar": bool(trig.loc[d]), "k8": bool(codes), "k202": "2.02" in codes, "earn": d in ed, "y": d.year})
    d = pd.DataFrame(rows)

    def line(name, g):
        any_ = g.k8 | g.earn
        print(f"  {name:28} n {len(g):5}  8-K same session {g.k8.mean():.0%}  (財報 8-K 2.02 {g.k202.mean():.0%}, 其他 8-K {(g.k8 & ~g.k202).mean():.0%})  "
              f"Yahoo 財報日 {g.earn.mean():.0%}  8-K 或財報日 {any_.mean():.0%}  都沒有 {(~any_).mean():.0%}")
    print(f"one-day drops over 2.5 ATR, {d.t.nunique()} stocks, from each stock's first 8-K on file:")
    line("all drops", d)
    line("radar dips (RSI2<10 new, >200d)", d[d.radar])
    line("all drops, 2022 on", d[d.y >= 2022])
    line("radar dips, 2022 on", d[d.radar & (d.y >= 2022)])
    d.to_csv(OUT / "r44-attrib.csv", index=False)


def replay():
    """Proposal A's gate: the app's grader (news.grade_8k with the full-text phrase lookup) on the 8-Ks around the known
    severe events, and on every 8-K of the last 90 days (anything it flags there is listed for a hand check)."""
    from ora_probata import fundamentals as F
    from ora_probata import news
    hit = have = 0
    for t, d, what in KNOWN:
        cik = F._cik(t)
        sub = F._sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
        pages = [sub["filings"]["recent"]] + [F._sec_get(f"https://data.sec.gov/submissions/{f['name']}") for f in sub["filings"].get("files", [])]
        day = pd.Timestamp(d, tz="UTC")
        got = []
        for p in pages:
            for form, acc, at, items in zip(p["form"], p["accessionNumber"], p["acceptanceDateTime"], p["items"]):
                if form == "8-K" and at and day - pd.Timedelta(days=1) <= pd.Timestamp(at).tz_convert("UTC") <= day + pd.Timedelta(days=5):
                    it = [i.strip() for i in (items or "").split(",") if i.strip()]
                    hits = news.text_hits(cik, acc, pd.Timestamp(at).tz_convert("UTC").to_pydatetime())
                    got.append((news.grade_8k(it, hits), it))
        crit = [g for g, _ in got if g[0] == "critical"]
        have += bool(got)
        hit += bool(crit)
        print(f"  {t:5} {d} {what}: 8-K {len(got)}  {'CRITICAL ' + crit[0][1] if crit else 'info ' + '; '.join(','.join(i) for _, i in got) if got else 'no 8-K'}")
    print(f"known events with an 8-K: {have}; flagged critical: {hit}")
    news.EVENTS.clear()
    news.LOG = OUT / "r44-replay-events.jsonl"
    news.LOG.unlink(missing_ok=True)
    n = news.scan_sec(sorted(k8().t.unique()), time.time())
    crit = [e for e in news.EVENTS.values() if e["level"] == "critical"]
    print(f"last 90 days: {n} 8-Ks graded, {len(crit)} critical:")
    for e in sorted(crit, key=lambda e: e["at"]):
        print(f"  {e['t']:5} {e['at'][:16]} {','.join(e['items'])}  {e['type']}  {e['url']}")


def reasons():
    """Proposal C's gate: the app's label (news.reason over the events file) on the radar's news drops since 2022,
    with the 8-K history as the events file. A 財報 label is checked against Yahoo's earnings dates."""
    from datetime import datetime, timedelta

    from ora_probata import news
    px, ern = pd.read_pickle(R43.DATA / "us.pkl"), pd.read_pickle(R43.DATA / "earnings.pkl")
    news.EVENTS.clear()
    for i, e in k8().iterrows():
        items = [x.strip() for x in e["items"].split(",") if x.strip()]
        news.EVENTS[i] = {"id": i, "t": e.t, "kind": "8-K", "at": e.accepted.isoformat(), "level": news.grade_8k(items)[0], "type": news.grade_8k(items)[1]}
    rows = []
    for t in sorted(k8().t.unique()):
        f = px[t].dropna(subset=["Close"])
        c = f.Close
        drop = (c - c.shift(1)) < -2.5 * plans._atr_series(f).shift(1)
        trig = (c > c.rolling(200).mean()) & (plans.rsi(c, 2) < 10)
        trig = trig & ~trig.shift(1, fill_value=False)
        ed = {x.tz_convert(R43.NY).date() for x in pd.DatetimeIndex(ern[t].index)} if t in ern and ern[t] is not None and len(ern[t]) else set()
        for d in c.index[(drop & trig).fillna(False).to_numpy() & (c.index >= "2022-01-01")]:
            j = c.index.get_loc(d)
            close = lambda x: datetime(x.year, x.month, x.day, 16, 0, tzinfo=R43.NY)  # noqa: E731
            why = news.reason(t, close(c.index[j - 1]), close(d))
            near = any(d.date() - timedelta(days=1) <= x <= d.date() for x in ed)
            rows.append({"t": t, "d": d.date(), "why": why, "earn_label": bool(why and "財報" in why), "earn_yahoo": near})
    d = pd.DataFrame(rows)
    lab = d[d.why.notna()]
    wrong = lab[lab.earn_label & ~lab.earn_yahoo]
    print(f"radar news drops since 2022: {len(d)}; labelled {len(lab)} ({len(lab) / len(d):.0%})")
    print(f"labelled 財報: {int(lab.earn_label.sum())}; of those Yahoo has no earnings date that day or the day before: {len(wrong)}")
    print(wrong.to_string(index=False) if len(wrong) else "")
    print("labels:", dict(Counter(lab.why).most_common(8)))


if __name__ == "__main__":
    globals()[sys.argv[1]]()
