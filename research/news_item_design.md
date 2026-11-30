# Item 11 新聞與議題: measurable and verifiable (2026-11-09)

## Goal
Make item 11 of the growth report measurable and verifiable: stable on the same material, citing news that really
says what the report claims, not double-counting items 1–10, and carrying information the other ten items lack.
Only then decide its weight, by rules written before the data is seen. Research directions stay apart from trade
signals. Not investment advice.

User decisions (2026-11-09):
1. Weight, including "reference only, not scored": accepted.
2. Holistic judgment or events scored by code: mine; events if better.
3. Repeated-run budget: only when the user picks the stock.
4. Tier 1 sources: mainstream financial news and magazines with credibility, and government documents.
5. Decision thresholds: the usual analyst standard.
6. 8-K backtest: only if it moves the result a lot.
7. Red flag or gate from item 11: mine.

## Frame
Raw-data grounding (before any change):
- 5 report versions exist: MU ×3 (rules 1, 2, 3), TSM ×1, UNH ×1 (rules 2). Only MU 20261109-165010 has item 11.
- Items 1–10 of MU scored `2222222111` in all three runs (11-07 12:14, 11-07 12:56, 11-09 16:50): a free
  test-retest baseline for the ten items. Item 11 has one run, so its stability is unknown.
- All four item-11 evidence rows of that report cite a source that items 2, 3, 8 or 10 also cite; S1 (the 9-30
  guidance) is cited by item 2 (EPS 預估) too, the same fact counted twice.
- data.sec.gov submissions work with the project's User-Agent (no email): MU has 130 8-Ks since 2017 with item codes
  and UTC acceptance times, plus an older file. Daily prices: 119 names, 2004-01 to 2026-10 (`research/data/us.pkl`).

The premise item 11 rests on, written down: "the direction of a company's recent news says something about its next
one to three months beyond what is already priced". It is untested here. Point-in-time 8-K history can test it
directly, and its answer decides whether item 11 counts in the total at all, so it runs first (decision 6: the
impact is the whole weight of the item).

Done means:
- P1. `research/r43_news_audit.py` reports, from the raw version files, the citation check failure rate (each cited
  page fetched again; date, numbers and names looked up in its text; unreachable pages named with the reason), the
  item 11 overlap with items 2, 3, 8, 10 by source and by fact, and the test-retest agreement and Cohen's kappa of
  the runs that exist; its `replicate` mode is ready for the stock the user picks.
- P2. The 8-K event study below runs as pre-registered and its output is saved; its verdict sets item 11's role.
- P3. Item 11 is computed by code from a structured event list (date, type, direction, materiality, source tier,
  reflected in which item); tiers come from a table in the skill; statuses only move toward M; severe event types
  from tier-1 sources raise a red flag; rules version 4; older versions unchanged; offline tests with mutations.
- P4. Every growth outcome row carries the shadow score without item 11 (derived from stored statuses, so every
  version has one); the pre-written decision rule runs in the daily review and shows its sample progress.
- P5. `test_app.py` and `./test_all.sh` pass; one real report under rules 4 checks the whole path; its usage is
  compared with the rules-3 report.

Rigor: high. The change alters how a score the user reads is computed; it is reversible by a rules version, so the
gates are pre-registration, mutation tests, a real report and the citation audit rather than a staged rollout.

## Pre-registered event study (written before the data is fetched)
- Universe: the stocks in `research/data/us.pkl` (SPY is the benchmark). Survivors only: names listed today, so
  bankruptcies and delistings are missing and severe-event drift is understated.
- Events: every 8-K in data.sec.gov submissions (recent list and older files) with acceptance from 2004-01-05.
  Item 9.01 (exhibits) is ignored; a filing counts under each of its other item codes.
- Timing: acceptance time (UTC) converted to New York. Day 0 is the first session whose 16:00 close comes after the
  acceptance. Prices are daily closes; no intraday data.
- Day-0 reaction r0: stock minus SPY return from the last close before acceptance to the day-0 close. It is the
  market's reading of the news direction, independent of any model.
- Drift: stock minus SPY return from the day-0 close to sessions +5, +20, +60, and from +20 to +80 (a report written
  about a month after the event). Signed drift = sign(r0) × drift, for events with |r0| ≥ 2%.
- Statistic: mean signed drift with month-clustered (CR1) t-statistics, clusters by the calendar month of day 0.
- Periods: design 2004-01 to 2021-12 with halves 2004–2012 and 2013–2021; held out 2022-01 to 2026-10.
- Criterion "news direction carries information": at +20 or +60, design t ≥ 2.0 with a positive mean (continuation),
  both design halves positive, and the held-out mean positive with t ≥ 1.0. The same test per item code with at
  least 200 signed design events.
- What the verdict does:
  - Met overall: item 11 stays in the total; event types that individually show a significant reversal (t ≤ −2.0)
    become context only.
  - Not met: item 11 becomes a reference field, shown but not scored, until the forward rule below promotes it.
    Severe events still raise red flags.
- The study never changes a trade signal.

## Pre-registered forward decision rule (written before any outcome exists)
Data: the review's growth rows for rules ≥ 4, each with the score with item 11 and the shadow score without it,
and the stock's return against SPY at 1, 3, 6 and 12 months.
- Statistic: Spearman correlation of each score with the excess return, pooled over matured reports; the difference
  (with minus without) gets a 90% interval by month-block bootstrap (blocks = report months).
- Minimum sample: 30 matured reports at the horizon, from at least 6 different months (the usual analyst floor for a
  rank statistic; below it the review shows progress only).
- Primary horizon 3 months; 6 and 12 months confirm when they have the sample.
- Actions:
  - Demote to reference: the 90% interval of the difference lies below 0 at 3 months. Code applies it at the next
    report: item 11's role is a pure function of the outcome log, like learn.py's states, and each version stores
    the role it was scored with. Like a learning rule that lowers risk, it needs no one's approval.
  - Promote a reference field back into the total: the interval lies above 0 at 3 months and the 6-month
    difference has the same sign. This is shown as a proposal; the user decides.
  - Otherwise: keep.

## Units (riskiest unknown first; each ends in a check)
- N1. The 8-K event study as pre-registered; its verdict sets item 11's role in rules version 4.
- N2. Audits from the raw version files: citation re-fetch check, item 11 overlap by source and by fact, test-retest
  agreement and kappa of the runs that exist, and a `replicate` mode for the stock the user picks.
- N3. Item 11 as a structured event list scored by code: source tiers from a table in the skill, overlap exclusion,
  red flags from severe types, role from N1; rules version 4; offline tests and mutations.
- N4. Shadow score without item 11 on every outcome row, and the forward decision rule as a pure function of the
  outcome log, shown in the review with its sample progress.
- N5. `test_app.py`, `./test_all.sh`; one real report under rules 4 (cost against rules 3); the citation audit on it.
- N6. Docs (`growth_news_item_summary.md`, this file), memory, trail.

No fan-out: every unit touches the same few files, and the study and audits are single scripts.

## Results (2026-11-09)
- Event study (`research/review_out/r43-events-*.txt`): 22,493 8-K filing days of 98 stocks, 2004-01 to 2026-10;
  7,433 signed (|day-0 reaction| ≥ 2%). Signed drift: +0.16% at +20 sessions (t 1.12), +0.15% at +60 (t 0.55),
  −0.10% at +20..+80 (t −0.37). Half 1 negative, half 2 positive, held-out about zero (+0.04% at +20, t 0.14). No item
  code passes: 2.02 (t 2.32) and 7.01 (t 2.07) fail half 1 and the held-out period; no code shows a significant
  reversal either. Standard error about 0.14% at +20 and 0.27% at +60, so a continuation larger than roughly 0.5%
  and 0.7% is ruled out: a small effect at most, not a test too weak to see one.
  Verdict: criterion not met. Item 11 becomes a reference field in rules 4.
- Citations (`r43-cites-*.txt`): 84 cited claims on 20 pages in 5 versions; 30 on www.sec.gov not fetched (SEC
  wants an email in the User-Agent), 13 refused (investing.com 403). Of 41 reachable: 32 fully found, 7 partial
  (17%: numbers the cited page does not print, such as 46.72 and 1213.56), 2 only dated, 0 found nothing. Item 11:
  4 of 4 hold (3 by script; the SEC release read by hand: 2026-09-30, $61.5 billion ± $1.5 billion, GAAP EPS
  $37.84 ± $1.00). Source dates missing from the page: 6 claims, all on one crnasia.com page.
- Overlap (`r43-overlap-*.txt`): item 11's 4 evidence rows all share a source with other items; 2 are the same
  fact (the 9-30 guidance in items 1 and 2; the Taoyuan plant pause in item 8).
- Test-retest (`r43-consistency-*.txt`): MU items 1–10, 3 runs (two on 11-07, one on 11-09, rules 1–3):
  agreement 100%, Cohen's kappa 1.00. Item 11 has one run; `replicate` waits for the user's stock.
- Rules 4 on a real report (MU 20261109-175847): statuses equal to rules 3 (`22222221111`); item 11 = 1 from 6 listed
  events, none counted (2 already scored elsewhere and flagged so by the model itself, 2 lead-tier sites, 2 pages it
  could not read); total 17/20 = 85.0 without item 11 (81.82 with it); no red flags. Usage 1.046 USD and 227 s
  against 1.032 USD and 240 s for rules 3: the event list costs about nothing.
- After it: MU items 1–10 agree in 4 runs (6 pairs, kappa 1.00). Citation audit with listed events: 61 reachable
  claims, 43 fully found, 14 (23%) with a number or name the cited page does not show, 1 with none; item 11: 8
  claims, 7 reachable, 1 partial.

## Independent review and fixes (2026-11-09)
One reviewer subagent (same model family as the author, so its agreement is weaker evidence) found four confirmed bugs;
each now has a test that fails when the bug is put back:
- The forward rule's horizons were keyed by integers; a review written to JSON came back with string keys and
  `review.text()` raised KeyError, which would have broken `/api/review` from the first nightly review that carried it.
- The renderer skipped fields whose value was null, so "要求的安全邊際：未設定" disappeared; it now skips only absent fields.
- The tier table was parsed after the paid Claude call; every table is now read before it.
- The table parsers dropped rows they could not match (a trailing space, a third column, a full-width comma, a
  `www.` pattern, 「是（重大）」); they now read cells, accept those edits, and raise MethodMissing on a row they cannot read.
Concerns taken: red flags need a negative, material event (a closed inquiry is good news) and are listed once; a quiet
item needs a real web search (`web["found"]`) besides the written scope; same-fact ignores dates, years and a lone
two-digit number; an unreadable date says so; `investors.com` is not a company IR prefix.
Left as is, stated here: counted events carry class 已公布實際值 (guidance included); the quiet case still trusts the
model's written scope once a search ran. Deviation from the pre-registration: demotion is not wired as code, because
item 11 is already a reference field; if a promotion is ever approved, wiring the automatic demotion
(`news_forward` → role at report time) is part of that change.

## Follow-up (2026-11-09 evening): where the results show, and the dead news feed
- Yahoo retired the feed behind `Ticker.news` (`/xhr/ncp` answers 404); yfinance raises "YAHOO! FINANCE IS CURRENTLY DOWN!" and
  `fundamentals._news` swallowed it. The ticker page's 最新消息 was gone, and no rules-3 or rules-4 report sheet carried the
  headline leads item 11 was designed with (checked in all six saved versions). `_news` now reads
  `yf.Search(t, max_results=0, news_count=12).news`, keeps stories whose `relatedTickers` include the stock, newest first,
  at most 8. An offline test with a fake search fails on each of four breakages (ticker filter, order, empty titles, error guard).
- The page shows each headline's date. The report dialog is 1180 px wide when it holds a growth report, so the event
  table's 內容 column gets about 350 px instead of 119 px; other dialogs keep 760 px. Checked in Chromium at 1440 and 390 px.

