# Daily review, learning rules and core pages (2026-11-07)

## Goal
After each day's close (21:00 London), when the day had strategy events or scores, the system reviews the day from its raw
records, keeps the result as evidence of each strategy's win rate, and changes strategy risk only by rules written down
in advance. The site shrinks to the few pages that are easiest to read.

User decisions (2026-11-07):
1. Trigger: whatever is easiest to read, plus major events.
2. One review a day at 21:00 London (after the US close; the crypto close of the previous night falls inside its window).
3. A proposal that passes its gates goes live automatically.
4. Sample sizes and significance: mine to set.
5. Delivery: the page, Mac notification, ntfy.
6. Pages: mine to sort; merge, hide or delete; delete what is not used.
7. Growth scores are a simulation record; the purpose is to see the hit rate. Record outcomes, do not adjust the scoring.
8. Catch up missed reviews after sleep or downtime.
9. Claude writes a short paragraph for each review.

## Done means (falsifiable)
- P1. For every date with an event, `data/review/<date>.json` exists after 21:00 or after the first scan once the server is
  back; it is built from raw records only; building it twice gives the same numbers; the page shows it; Mac and ntfy get
  a push when it holds live or major items.
- P2. Replayed over the 250-day live-pipeline replay book, every closed plan's R and return in the review equal the values
  recomputed from the book's own fields, and the per-plan rule check finds no plan the replay of the rules disagrees with.
- P3. The learning rules are one versioned table (statistic, minimum sample, threshold, action, restore). A 2-year
  walk-forward on research trades compares them with never adjusting, out of sample; on null data drawn from the
  research distribution they rarely act (pause and promotion at most 5% of kind-runs).
- P4. Automatic changes are limited to a kind's risk state (full, half, paused) and a filter's promotion to half-risk live;
  the user's settings and real orders are never touched; every change is logged with its evidence and rules version;
  rollback is choosing an earlier version.
- P5. The navigation has at most 5 core pages; old URLs of removed pages open the page that took their place; the
  background loops (radar, paper, fund, bots) keep running; the measured tasks take fewer clicks.
- P6. `./test_all.sh` passes, and `test_app.py` covers the review, the rules and the redirects.

## Scope and rigor
About 1,000 to 1,500 changed lines plus deletions: `learn.py` (rules), `review.py` (the daily record), hooks in `plans.py`
and `radar.py`, endpoints in `app.py`, the review page and navigation in `web/`, tests, and two research scripts.
Rigor is high: the rules change future sizing without asking, and page deletions remove features. Gates: walk-forward and
placebo before the rules act; replay reconciliation; a backup before deleting code (the project is not a git repository);
the full system test.

Blockers found while grounding:
- No usage data: `start.sh` runs uvicorn with `--no-access-log`, and the browser keeps none. Page calls rest on content,
  duplication and stored data (the journal has never held a position).
- The live record is small (9 closed live plans, 37 shadow). Month-clustered rules will not fire for months; research
  history is the main evidence for the rules.
- The 7-day Claude window was at 80% (resets 2026-11-09 00:00), so the work runs in one conversation, not fanned out.

## Existing review and learning pieces (inventory)
| Piece | Reads | Runs | Writes / shows |
|---|---|---|---|
| Live record and alarm (`plans.record`) | `data/plans.json` closed plans, `RECENT`, research sd | every scan | radar page "實戰成績 vs 研究"; `alarm` when n >= 10 and the live mean is below exp - 1.645 sd/sqrt(n) |
| `live_cut` (`plans.open_plan`) | the alarm above | each new live plan | the plan opens at half risk |
| Shadow book and `VERSUS` | `shadow_closed` by reason | every scan | radar "對照組"; filter flag at n >= 20 |
| `plan_alarms` | record and shadow flags | every scan, once a week per key | watch alerts (pushed) |
| Signal scorecard (`score_alerts`, `scorecard`) | `alerts.jsonl`, 1-minute closes | slow loop | `outcomes.jsonl`; radar "訊號成績單" |
| Flip calibration (`learn_knots`) | `calib.jsonl` | at start and refits | the flip-odds map (min 300 leg-bars, shrunk to the prior) |
| `daily_digest` | account marks, open plans | 00:10 UTC | info alert (not pushed) |
| `weekly_review` | alerts, outcomes, calibration, closed and shadow plans, market record, downtime, fund tracking | Mondays 00:15 UTC | info alert |
| `market_record` | the live rules replayed on the last 365 days (40 coins, US frames, weekend archive) | weekly | `data/market_record.json`; "近一年市場" column; `weak` flag |
| Morning brief | snapshot, earnings | 07:30 local | alert |
| `fund_health` | fund, prices | every 10 min | health alerts |

## Design
- Learning is one pure fold over the trade history (`learn.py`): each kind's state (full, half, paused) and each filter's
  promotion follow from the closed trades in time order. The same function sizes new plans in `plans.open_plan`, builds
  the review's change log, and runs the research walk-forward. Nothing mutable is stored; the log is the diff between
  consecutive reviews.
- The daily review (`review.py`) is one JSON file per date in `data/review/`, built from `plans.json`, the account state
  files, `alerts.jsonl`/`outcomes.jsonl`, growth report versions, the downtime log and the learning fold.
- Pages: 今日 (the market page trimmed), 即時雷達, 復盤 (new), 個股分析, 模擬帳戶 (fund, paper and bots merged).
  Removed: 今日訊號, 部位日誌, 策略回測, 參數優化, 投組實驗室.

## Order of work (riskiest first, verification before features)
1. Baselines: page task timings before any UI change; a backup of every file to be changed or deleted.
2. `learn.py` with unit tests on synthetic sequences.
3. Research walk-forward and placebo on research trades; set the rule numbers from the result.
4. Hooks in `plans.open_plan` and the radar alerts; replays still equal (`test_all.sh`).
5. `review.py`, catch-up, push, Claude paragraph; replay reconciliation over 250 days.
6. Pages: the review page, the merged simulation page, deletions and redirects.
7. Task timings after; browser checks; full test; docs and memory.

## As built (2026-11-09)
Each done-predicate, with the evidence that meets it:
- P1. Reviews for 10-31 to 11-08 were built by the radar on its own (catch-up after sleep included); 11-08 was built at
  21:00 and pushed. Building is idempotent (a day with a file is never rebuilt). The page is `#review`.
- P2. `./test_all.sh` reconciles the review over the replays: crypto 170/170, US dips 86/86, earnings gaps 90/90 closed
  plans, each in exactly one review, return recomputed from its own prices equal, rule check agreeing (crypto and US).
- P3. `learn.RULES` v0 and v1 (v1 active). Walk-forward on research trades: never 2.17, v0 2.18, v1 2.18 Sharpe; paired
  daily difference −0.08%/yr, t −0.05 (no measurable gain or cost). Placebo: pauses 0%, promotions 0–2% (news filter only),
  halving fires in 10–35% of two-year null runs. Detection power is low: an edge that vanished is caught in 2% (trend B)
  to 62% (crypto dip B) of two-year runs.
- P4. `plans.route()` is the only place the rules touch sizing (half, paused to shadow, promoted filter at half). The
  settings dialog now merges into stored settings, so keys it does not show (heat_us) survive a save. No order code exists.
- P5. Five pages: 今日, 即時雷達, 復盤, 個股分析, 模擬帳戶. Old hashes redirect (`ALIAS`, tested in "redirects ok").
  Five timed tasks need 6 clicks instead of 12 (`review_out/page_tasks_before.json`, `page_tasks_after.json`); the three
  accounts' equity takes 0.6 s and 1 click instead of 7.6–9.9 s and 3 clicks. `research/feature_ledger.py` checks that
  every removed front-end item and route has a recorded reason.
- P6. `./test_all.sh` 全部通過 on 2026-11-09 after all changes.

Changes beyond the design, found while building:
- Downtime is a major event only when it cost a signal (a shadow plan marked stale in the window). Every review from
  10-31 to 11-08 had been flagged for this MacBook's 38–130 minutes of daily sleep, which buried real events. The stored
  reviews were cleaned the same way (backup in `review_out/review-backup-20261109/`).
- A Claude paragraph that failed or was skipped is retried hourly while its day is recent, at most 3 tries, without a
  second push. The 11-08 paragraph had failed on the weekly usage limit; the retry wrote it at 11:48 the next morning.
- More dead code went with the pages: the watchlist scan, `engine.grade`, `rs_ratings`, `watch_row`, `trade_plan`.
- The after-run of the task timer waits for each answer (stops in the plans box, the day panel, the strategy table,
  numbers on all three account cards), stricter than the targets first written.

- An independent review (one subagent, same model family) found two confirmed bugs and four plausible ones; all six were
  fixed and checked: the review page now follows the newest day unless the reader picked one, tab and alias lookups use
  only their own keys, the watchlist star appears only when the watchlist is known, the home page retries until the
  radar's levels arrive, and a crash in the paragraph code counts as a failed try (`review._words`), so the day is saved
  and Claude is not asked again on every scan.

- User feedback the same day (「股票總攬不見了 我仍需要一個網頁進行整體股票的清單」): the watchlist table had lived inside
  the 今日訊號 code and went with it. It is back as a sixth page, 股票清單 (`/api/stocks`, warmed in the background
  loop; old `#signals` opens it), with a 下次財報 column. P5 now reads at most 6 pages. The ledger gained a visible
  layer (headings and tab labels by old code section) that fails on exactly this kind of loss.

Open: the live record is still small, so pauses and promotions cannot fire for months; the halving rule will sometimes
cut a kind that is fine (the price of reacting within 10 trades).
