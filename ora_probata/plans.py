"""交易計畫: turn a signal into a plan a person can act on (direction, entry, stop, exit, position size) together with
what the research says about it, then follow the plan until it is closed so the live record can be compared with the
research. Every number here comes from a test in research/; nothing is investment advice.

Crypto trend (research/r1*.py, 2026-10-26; 58 coins including ones that died, 2017-2026, 0.07%/side + funding):
entry at the daily close where the 20/50/100-day vote turns fully long (+1) or short (-1).
- Exit: the first close back below any of the three averages (best of 3 exits: holding until 2 or 3 averages are
  lost gave Sharpe 0.92 / 0.10 instead of 1.31).
- Stop: 1.5 ATR(14). Stops barely change results (Sharpe 1.26-1.31 from none to 1.5 ATR): 85% of exits are the close
  rule; the stop is for crashes.
- Fixed take-profits HURT: all-out at 2R or 3R drops Sharpe to 0.62-0.86 and the last 4 years to about zero; half at
  2R/3R to 0.70-0.85. The edge is a few huge winners (median trade -3.4%, top 3% +78%), so targets are shown as odds.
- Regime: longs only while BTC closes above its 200-day average (Sharpe 1.24, 2022-26 0.71 vs 0.45 unfiltered; longs
  against it averaged -3%). Shorts are weak everywhere (Sharpe ~0.3): offered only with BTC below its 200-day, half risk.
- Entry: buying the close makes the most per signal (+5.9%); a limit 0.5 ATR lower, good 3 days, fills 66% with a
  higher win rate (31%) and Sharpe (1.29) but misses some of the biggest runs (+3.6% per signal).
- The faded B grade (research/r4h_trend_b_split.py): its quiet near-the-high kind earned +7.9% a trade in 2017-21 and
  -0.3% since 2022, the loud kind (volume from deep below the high) +5.8% and +3.1%; yet dropping either kind lowered the
  account's Sharpe in both universes (2.15 -> 2.04-2.13, 2.20 -> 2.11), so both stay.
- Strength against BTC (research/r4f_trend_rs.py, r4g_trend_rs_account.py): alts weaker than BTC over 30 days made the
  better trend longs in 2022-26 (+6.4% vs +0.1% a trade) but not in 2017-21 (+8.3% vs +8.9%); as a third grade point or
  as the priority within a grade it helped one universe and hurt the other. Not used.
- Breakout margin (research/r4d_trend_margin.py, r4e_margin_account.py): signal closes no more than 0.1 ATR over the
  highest average were the weakest trades in both halves (+2.6% / +0.8% a trade) and whipsawed most, but dropping them
  helped the 20-coin account (Sharpe 2.13 -> 2.28) and hurt the 58-coin one (2.16 -> 2.05): not robust, not used.
- Grades (research/r4*.py): two conditions were better in BOTH halves: entry-day volume at least its 20-day average,
  and price within 20% of its 90-day high. Both: +9.0% a trade, PF 3.1, 2022-26 Sharpe 0.88 (grade A, full risk). One:
  +3.2%, PF 1.8 (B, half risk). Neither: 2022-26 Sharpe -0.68, so no plan. Breadth, relative strength, extension,
  volatility, trailing and time stops did not help consistently. Shorts only on coins weaker than BTC over 30 days
  (Sharpe 0.30 -> 0.42).

US stock perps (research/r2_us.py; 119 large US stocks and ETFs 2005-2026, 0.08%/side + 5%/yr funding): trend,
breakout and pullback signals earned the stock's own drift and nothing more, and every short signal lost money on large
caps. The one with timing value: RSI(2) dips while above the 200-day (Connors), out at the first close above the
5-day average. Stops kill it (any stop within 2 ATR takes Sharpe 0.42 to about 0), so the plan has no stop, only a
3 ATR disaster line. Refined (research/r5_rsi2.py): RSI(2) under 5 and SPY above its 200-day: Sharpe 0.42 -> 0.64,
drawdown -34% -> -17%, both halves better; +0.43% a trade, 67% winners, +0.23% over the stock's drift (t 5.3).
Out of sample (research/r14b_us_oos.py, 1995-2004 incl. the 2000-02 crash, 75 names never used in the design): the
refined rule made +1.23% a trade, 74% won, drawdown -12%, against +0.89%, 69%, -20% for the old one. The edge was
bigger before it was published (2008) and has shrunk since, but it has never gone away. The crypto plans' early
check (r14, 2015-16, only BTC and LTC traded then) pointed the same way but is too small to prove anything.

Crypto dips (research/r6*.py): the same RSI(2) < 5 dip on coins above their 200-day while BTC is above its 200-day,
out at the first close above the 5-day: 1,000 trades on 58 coins 2017-2026, 65% won, +2.1% a trade (median +2.0%),
PF 2.0, both halves positive. Stops hurt here too (1.5 ATR: +0.5% a trade), a 10-day time exit costs nothing. The worst
trade lost 48%, so it runs at half risk with a 3 ATR disaster line used for sizing. Exits (research/r18b_dip_exits.py): a close above the prior
day's high did better in 2017-21 (+4.5% vs +3.5%) but the same in 2022-26 (+1.9%), the 10-day average worse lately, so
the 5-day exit stays (unlike the US dip, where the prior high won everywhere). US dips caused by a one-day drop of
more than 2.5 ATR (earnings, news) had no edge (+0.10% over drift, t 0.5): graded C at half risk.

One account following the signals together (research/r8*.py, 2018-2026, the app's sizing): crypto trend A + B and
crypto dips, 1% risk per trade, 6% total, gave Sharpe 2.1 in both universes (today's 20 coins + 21 stocks: CAGR 61%,
drawdown -33%; 58 coins incl. dead ones + 119 US names: CAGR 74%, drawdown -35%). Adding trend shorts cut Sharpe to
1.6 even at a quarter of the risk; US dips sharing the budget cut it to 1.45 on the broad set (they crowd out trend
trades), so shorts are only followed in the shadow book and US signals get their own small budget (heat_us). 2% per
trade under the same 6% cap skipped so many signals that it did worse than 1% (Sharpe 1.45 vs 1.63 with everything).
Crypto shorts on overbought bounces in downtrends lost in every variant (squeezes; worst trade -260%).

Volatility-regime sizing (research/r8j_vol_scaling.py): scaling each trade's risk by BTC's 30-day vol against its 1-year
median (0.5-1.5x, or cuts only, with or without the heat cap) moved Sharpe +0.06 on the 20 coins and -0.03 on the 58:
the ATR-based size already absorbs volatility. Not used.

Exit on the close, not on a resting stop (research/r15_stop_exit.py): an intraday stop at the same moving level cut the
average trade from +5.6% to +1.9% (+3.9% with a 2% buffer), because intraday breaks below the averages often recover by
the close. The plan says so, so nobody replaces the close rule with a stop order.

Acting late (research/r9_delay.py, hourly candles, last 2 years, 20 coins): plans fire at 00:00 UTC, when a person in
Europe or Asia may be asleep. Trend entries 8 hours late lost about 0.4% of the 7.1% average (24 hours: 1.1%), while a
limit 0.5 ATR under the close filled 54% and those fills averaged -0.1% (the trades that come back are the failures),
so trend plans say "buy when you see it", no limit. Dip entries were not hurt by delays at all, and the same limit
(72 hours) filled 60% with +4.7% per fill (+2.8% per signal, vs +2.4% at the close), so dip plans offer it.
How late a plan found late is still taken (research/r35_late_window.py, every live-rule signal entered 0-23 hours after
the close on hourly candles, the 20 streamed coins 2024-26 and the other 20 plan coins on Pionex 2025-26): trend entries
lost about 0.05% an hour in both sets (trend A +11.6% -> +10.4% per signal over 23 hours, the other set +1.0% -> -0.1%
in a weak year), dips nothing measurable. Trend A and the dips are taken up to 23 hours late; trend B (about +0.5% a
trade since 2022, about 0 here, below 0 from 4 hours late in both sets) only within 8 hours.

Grading the US dip (research/r20*.py): mean reversion pays when the selling is market-wide, not when one stock falls
alone. Three facts known at the signal close each split the trades in 2005-15, 2016-26 and out of sample 1995-2004: SPY
RSI(2) < 30, the stock > 6% above its 200-day, a 5-day drop of 2.5 ATR or more. 2-3 of them: +0.75% a trade (t 9 over
drift, both halves); 0-1: +0.12%, nothing over drift. A limit under the close (0.25-1 ATR, 1-3 days) earned less per
signal than buying the close. One-day drops over 2.5 ATR (news) are followed in the shadow book only. On the 51 Pionex
stock perps outside the design set (small caps, recent listings, ETFs; 2011-2026, research/r20d_pionex_universe.py):
2-3 points +1.0% a trade (+0.76% over drift, t 3.2), 0-1 points -0.3% (t -2.1): the filter matters even more there.
Exit (research/r20e_rsi2_exits.py): on the graded trades the first close above the prior day's high beat the first close
above the 5-day average in the design halves, out of sample 1995-2004 and on the Pionex-only names (+0.77% vs +0.75% a
trade in the design set, 1.6% vs 1.5% out of sample), and in the US budget (CAGR 7.7% vs 7.0%, Sharpe 1.00 vs 0.95, both
halves). The 10-day average made more per trade but held twice as long. A resting sell limit at the prior high made
about 40% less. Buying the perp after hours instead of the official close (research/r20f_rsi2_afterhours.py, 100
graded signals in the Pionex era): the perp sat within 0.1% of the close on average from 17:00 to 19:00 New York.

Found late (research/r39_rsi2_late.py, 112 graded dips on the Pionex perps' hourly candles, Oct 2025 - Oct 2026): bought
on the perp up to 9 hours after the close they made as much as at the close (+3.0% vs +2.9% a trade, both halves);
12 hours +2.7%, the next open +2.1%. So a dip found within 9 hours (after midnight New York too) is still a plan, at the
perp's live price; later it goes to the shadow book.

Funding on Pionex US stock perps (research/r25_funding_us.py, 113 perps since listing): longs paid a median 10.6% a year
(research assumed 5%), 71% of prints positive, prints every 1, 2 or 8 hours; the dearest were DRAM 61%, AXTI, NOK, LITE
and MU 27-29%. Over an earnings-gap hold that is about 0.5% (0.3% assumed), over a dip about 0.1%. Plans show the live
rate when it is 15% a year or more, and the live record charges the rate seen at entry. Crypto perps on Pionex (research/
funding_crypto.py, the 40 plan coins since 2023) charged longs a median 6.1% a year, 0.5% over the last year: the 10%
the crypto research assumed is on the safe side.

In one US budget (research/r20c_us_budget.py, 2013-2026, 2% heat, dips at most half): earnings gaps alone CAGR 6.0%,
Sharpe 1.00; adding every RSI(2) dip cut it to 5.0% / 0.64 (2020-26 the dips alone: Sharpe 0.12); adding only the
2-3 point dips gave 7.1% / 0.96 with the same drawdown (-13%). The earlier r8h figures used the look-ahead volume grade.

Before earnings (research/r19_pre_earnings.py, 4,054 reports): buying 5-10 sessions before a report and selling the
last close before it beat SPY by +0.3-0.4% a trade (t 4, both halves), whatever the trend at entry (an apparent trend
split came from measuring it at the end of the hold). Real but small, and small frequent US edges dilute the US budget
(r8h), so it is shown as context next to the earnings list, not offered as a plan.

Earnings gaps (research/r11*.py; 100 large US stocks, 4,027 reports 2013-2026): a report that gaps the stock up 10% or
more, or 7% while it was above its 60-day average, keeps drifting the same way. Bought at the reaction day's open and
held 15 sessions with a 2.5 ATR stop: 328 trades, +3.2% a trade (t 4.0), 53% won, both halves positive (+2.8%, +3.7%).
Tighter stops (1.5 ATR, the gap day's low) gave back half of it; gap-downs drifted too little to short. Smaller gaps
(under 7%) did not drift at all. On the Pionex stock perps outside the design set (research/r21b_pead_pionex.py, 34 small and
mid caps, 173 gaps 2010-2026): +5.2% a trade (t 2.7), but the median trade lost 3.7%: a few big winners carry it, as in
the design set, so the 2.5 ATR stop and ATR-based size matter more there. After-close reports in the Pionex era (research/r26_pead_evening.py,
16 cases): a perp already 7%+ up at 18:00 New York opened about 4% higher still, every one with a qualifying gap, and
entries that evening made +6.3% over the 15 sessions against +2.2% from the open. Too few to trade on: the heads-up says
so and the shadow book follows each evening entry ("pead_eve"). Entering after the opening rush (the plan is found after 09:31;
research/r21d_pead_intraday.py, 135 gaps since Nov 2024 on hourly bars): the 10:30 price matched the open on average and
the trade from it was no different (-0.2%, t -0.4); a fade seen in the Pionex-era sample of 29 (r21c) was noise.

Weekend reversal (research/r3*.py): Pionex stock perps trade through the weekend with nothing to hedge against, and
their weekend move partly undoes itself by Monday's pre-market (62 weekends, Sep 2025 - Oct 2026: about 40% reverses;
market-wide t -2.1, per stock t -1.7). As a trade: the first hourly close 2.5% away from Friday's close between Saturday
12:00 and Sunday 17:00 New York, faded, half the way back to Friday's close as the target, a stop if the move triples,
otherwise out Monday 09:00: 94 trades over 33 weekends, 84% won, +0.67% a trade after costs, both halves positive,
weekend-clustered t 2.0. Out of sample (research/r3d_weekend_oos.py): the same rule on the 88 other Pionex stock
perps, never used in the design, gave 254 trades, 78% won, +0.42% a trade, weekend-clustered t 2.1, so it now runs on
every validated stock perp. Young (14 months), so it runs at half risk. Counter-evidence: an earlier study of the SPOT
stock tokens (engine.MOM_RESEARCH rejected) found the weekend move carried into Monday's open with slope 0.73 and a
plain fade won about half the time, no edge after fees; the perps reverse more and the plan takes profit halfway.
Split by facts known at the trigger (research/r22_weekend_split.py, 359 trades, 41 weekends): the first perps to trigger
in a direction reverted most (+0.9%); once three or more had triggered the same way (a market-wide move, likely real
news) the fade earned about nothing in both halves. The US budget only fits the first one or two triggers of a weekend,
which are the good ones, so there is no extra filter. Bigger moves reverted more (5%+: +2.3% a trade). A trigger scaled to each
stock's volatility (k x ATR, or the larger of 2.5% and k x ATR; research/r22b_weekend_volth.py) did no better per unit
of risk than the plain 2.5%. The live trigger (any 5-minute close 2.5% away that was also away five minutes earlier)
against the researched one (the first hourly close) on Pionex 5-minute candles of the last five weekends, 60 perps
(research/r3e_weekend_live_rule.py): live 41 trades +1.9% each, research 37 trades +1.4%, every one closed at its
take-profit; on the same events live entered 25 minutes earlier and made more. The live rule stays; five weekends is still
a small sample, so the grade stays C.

Gaps without an earnings report (research/r37*.py; inside each stock's known report record): gap-ups under the earnings
rule made +2.8% a trade (design 2020-26) and +7.2% (Pionex-only names), but month-clustered t was 0.7-1.4 against the
market and about 0 against the stock's own drift, and adding them to the US budget cut its Sharpe (0.96 -> 0.92,
halves disagreeing). Buying news gap-downs (they rebounded: shorting them lost ~5%) made +4-8% a trade with no
clustered significance over drift and single losses of 50-60%. Neither is used. The same stricter test on the earnings
gaps themselves: +3.5% a trade over SPY (month-clustered t 2.3, 125 months), but only +1.4% (t 0.2) over the stock's
own prior-year strength: most of the profit is strong stocks staying strong, which is why its evidence reads 中.

More coins (research/r41_more_coins.py): the 34 other Pionex crypto perps with 400+ days of history, by the same rules
since 2024: trend A +2.9% a trade against +9.7% on the 40 plan coins, and their dips' high averages came from a couple
of illiquid outliers (median +0.6%). The plan universe stays at 40. Inside the 40, the less traded half (research/
r41b_liquidity_split.py) did no worse: trend A +18% vs +1% a trade (a few big runs; medians alike), dips alike.

Evidence clustered by month (research/r38*.py; trades bunch in selloffs and rallies, so per-trade t overstates): the
graded US dip stays strong (t 5.4-9.6 by month in both design halves and out of sample, 2.9 on the Pionex-only names;
against SPY +0.1-0.7% a trade, t about 3: part of the edge is the market's own bounce, which an unhedged trade keeps).
The crypto plans are carried by a few strong months: trend A +11.3% a trade 2017-21 (t 2.3 by month) and +6.9% 2022-26
(950 trades in 37 months, t 1.0); dips A t 3.1 / 1.7. Their real test is the account's (Sharpe about 2 over 2018-26,
dead coins included), which already prices that bunching in; the labels stay.

Calendar and close-location edges (research/r34*.py): the turn of the month (buy the last close of the month, sell
the 3rd session) on SPY, QQQ, IWM and DIA made +0.3% a trade in 1994-2003 and about 0 after 0.16% and 10%/yr funding
since 2004; buying a close near the day's low (IBS < 0.2) for one day lost after costs in every period. Graded RSI(2)
dips whose signal close sat in the upper half of the day's range (IBS > 0.5, 10-15% of them) made about +0.1% a trade
against +0.8% in both design halves and on the Pionex-only names (+0.9% vs +1.6% out of sample), but dropping them
cut the US budget's Sharpe (0.96 -> 0.92; dips alone 0.97 -> 1.07): too few to matter there, so the rule is unchanged.

Earnings gaps found late (research/r40_pead_late.py; the server down at the open): bought at the reaction day's close
instead of its open they made +1.7-4.1% a trade against +3.3-5.9% (two thirds, positive in every set), so a gap found
after 11:00 New York is still a plan until 15:30, at the live price, and its ticket says it is late.

Earnings gaps split by facts known at the open (research/r21_pead_grade.py): nothing held up. SPY under its 200-day
looked bad (+0.4% vs +3.8%, 55 trades) but that was 2022 alone; the same regime in 2020 and 2025 did well.

A plan the risk budget leaves at zero size is not pushed; the shadow book follows it ("full").

Orders (research/r27*.py), as each notification spells them out for Pionex (1x, the perp, the size in units):
- Trend: market entry, a real stop order 1.5 ATR away, no take-profit; out on the close rule by hand.
- Dips (crypto and US): no near stop. A stop order at the 3 ATR disaster line cut the average trade by 14-15% (crypto
  +2.66% -> +2.26%, US +0.77% -> +0.66%) without improving the crypto worst case, so the only order is an insurance stop
  5 ATR under the entry (costs about 0.05% a trade). The disaster line still sets the size.
- Crypto dip entries: A grade at the close; B grade by a buy limit 0.5 ATR under it for 72 hours, which beat the close
  in both halves for B (2017-21 +1.8% vs +1.0% per signal, 2022-26 +2.7% vs +1.8%; about 60% fill) but not for A. The
  plan waits as "pending": filled when the price trades at the limit, cancelled when it expires or the bounce comes first.
  Score 3 dips (all three points) averaged +10.2% (86 trades; +3.2% since 2022) against +2.2% for 2 points, and the
  ticket says so, but giving them 1.5-2x the risk moved the account by about 0.01 Sharpe (research/r18c_score_size.py):
  too rare to matter, so they keep the A-grade size.
- Earnings gaps: market at the open, a real stop order 2.5 ATR away, out after 15 sessions by hand.
- Weekend fade: market entry, a take-profit limit half way back, a stop order at three times the move, out Monday 09:00.

Funding extremes as their own signal (research/r10b-d): the first close with 3-day funding between -100% and -20% a
year (crowded shorts) led a 10-day long +3.0% a trade (both halves, either BTC regime; +2.5% with Pionex's own prints
since 2023; mostly price, 0.8% was funding received; only 6% overlap with the dips), and shorting crowded longs lost.
But in the account the squeeze longs cut Sharpe (2.31 -> 1.96, 2.32 -> 1.81) even on their own budget: they lose
together with the other crypto positions in panics. Shown as context on the market page, not a plan.

Commodity perps (Pionex XAU, XAG, WTI, BRENTOIL; research/r28*.py on futures and ETFs since 2000): the crypto trend
vote earned +0.0-0.4% a trade long (none significant, about zero since 2013) and lost short; RSI(2) dips were flat or
negative except gold (+0.3%, t 1.2); slow trend following (10-month average, 12-month momentum) matched buy and hold
on gold (Sharpe about 0.4) with no timing edge, and nothing on oil or silver. No commodity plans.

Exits (research/r24*.py): a resting sell limit at the 5-day exit level instead of waiting for the close cut the dip trades
(US +0.75% -> +0.57%, crypto +2.6% -> +1.1%). Selling 8 hours after the close cost about 0.3% (trend) and 0.35% (dip).
Grades by coin (research/r23_coin_split.py): trend A and the dip score hold on two disjoint halves of the coins in both
periods; trend B earned about nothing per trade in 2022-26 yet still raised the account's Sharpe (2.11 vs 1.99)."""
import json
import math
import os
import shutil
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from . import learn

DIR = Path(__file__).parent.parent / "data"
STATE, FILE = DIR / "state.json", DIR / "plans.json"
DEFAULTS = {"account": 100_000.0, "risk_pct": 1.0, "max_pos_pct": 20.0, "heat_max": 6.0, "heat_us": 2.0}
GROSS_MAX = 1.0  # all open plans' notional together, x the account: the research account never borrowed (cash-limited)
INS_ATR = 5.0  # dips: a real stop order this far under the entry is crash insurance only (research r27: costs ~0.05% a trade)
GAP_S = 150  # a plan nobody priced for this long was not watched: server down, Mac asleep or network out
LIMIT_ATR, LIMIT_HOURS = 0.5, 72  # B-grade crypto dips: a buy limit this far under the close, good this long (research r27b)
EVIDENCE = {"trendA": "強", "trendB": "中", "trendC": "弱", "cdipA": "強", "cdipB": "中", "rsi2": "強", "pead": "中", "weekend": "弱（試驗中）"}
US_KINDS = ("rsi2", "weekend", "pead")  # US stock perps: their own risk budget, so they never crowd out the crypto trend trades
ET = ZoneInfo("America/New_York")
LOCK = threading.RLock()

_U = {"since": "2017 年起", "universe": "58 檔幣（含已下市）"}
TREND = {  # by grade; the side is part of the grade
    "A": {"side": 1, "name": "趨勢做多", "n": 1533, "win": 0.279, "avg": 0.0895, "sd": 0.558, "pf": 3.07, "hold": 4, "hit": {2: 0.31, 5: 0.17}, **_U,
          "grade": "A", "risk": 1.0, "why": "成交量放大，而且離 90 日高點不到 20%"},
    "B": {"side": 1, "name": "趨勢做多", "n": 1963, "win": 0.211, "avg": 0.0322, "sd": 0.325, "pf": 1.79, "hold": 3, "hit": {2: 0.21, 5: 0.10}, **_U,
          "grade": "B", "risk": 0.5, "why": "成交量放大或靠近高點只符合一項"},
    "C": {"side": -1, "name": "趨勢做空", "n": 2599, "win": 0.321, "avg": 0.0092, "pf": 1.26, "hold": 5, "hit": {2: 0.17, 5: 0.03}, **_U,
          "grade": "C", "risk": 0.5, "why": "BTC 在 200 日線下，這檔近 30 天比 BTC 弱"},
}
RSI2 = {"name": "短線超賣反彈", "n": 3347, "win": 0.711, "avg": 0.0077, "sd": 0.0365, "pf": 1.93, "hold": 3, "since": "2005 年起", "universe": "119 檔美股",
        "grade": "A", "risk": 1.0, "disaster_atr": 3.0}  # score 2-3 (r20b), out at the first close above the prior day's high (r20e)
RSI2_WEAK = {**RSI2, "n": 3494, "win": 0.642, "avg": 0.0012, "sd": 0.0347, "pf": 1.12, "grade": "B"}  # score 0-1: shadow book only
PEAD = {"name": "財報跳空延續", "n": 328, "win": 0.534, "avg": 0.0322, "sd": 0.144, "pf": None, "hold": 15, "since": "2013 年起", "universe": "100 檔美股",
        "grade": "A", "risk": 1.0, "stop_atr": 2.5, "days": 15}
# A volume grade (r16) was look-ahead: it used the reaction day's full volume for a trade entered at that day's open.
# Entered at the close instead (r16b), high-volume gaps did no better (+2.1% vs +2.9% for quiet ones). Not used.
RSI2_NEWS = {**RSI2, "n": 353, "win": 0.612, "avg": 0.0035, "pf": 1.29, "grade": "C", "risk": 0.5}
CDIP = {"name": "加密超跌反彈", "n": 404, "win": 0.700, "avg": 0.039, "sd": 0.15, "pf": None, "hold": 4, "since": "2017 年起", "universe": "58 檔幣（含已下市）",
        "grade": "A", "risk": 1.0, "disaster_atr": 3.0, "days": 10}  # score 2-3 of: quiet volume, far above the 200-day, BTC oversold too (r18)
CDIP_B = {**CDIP, "n": 441, "win": 0.644, "avg": 0.0136, "sd": 0.12, "grade": "B", "risk": 0.5}  # score 1
WEEKEND = {"name": "週末回歸", "n": 348, "win": 0.80, "avg": 0.0049, "sd": 0.036, "pf": None, "hold": 1, "since": "2025 年 9 月起", "universe": "68 檔美股合約",
           "grade": "C", "risk": 0.5, "th": 0.025, "tp": 0.5, "stop": 2.0}
STOP_ATR = 1.5
ALARM_N = 10  # closed trades before the live record is compared with the research
COST = {"trend": 0.0014, "rsi2": 0.0016, "weekend": 0.0016, "cdip": 0.0014, "pead": 0.0016}  # round trip, as in the research


# ---------------------------------------------------------------- sizing
def settings() -> dict:
    """Account size and risk budget from the journal settings (the same file the app writes)."""
    try:
        s = json.loads(STATE.read_text(encoding="utf-8")).get("settings", {})
    except (FileNotFoundError, ValueError):
        s = {}
    out = {k: float(s.get(k, v)) for k, v in DEFAULTS.items()}
    if s.get("base") == "TWD":  # ponytail: fixed 32 TWD/USD, the plans are in USDT; pass the live rate if it ever matters
        out["account"] /= 32
    return out


def atr(f: pd.DataFrame, n: int = 14) -> float:
    """Wilder ATR of the last bar (columns High Low Close)."""
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return float(tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean().iloc[-1])


def rsi(c: pd.Series, n: int) -> pd.Series:
    """Wilder RSI, the same formula as the research."""
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def rsi2_trigger(c: pd.Series, th: float = 5.0) -> float:
    """The highest next close at which Wilder RSI(2) falls under th. With alpha 1/2 a close x below the last one
    gives up' = up/2 and dn' = (dn + x)/2, and RSI' < th  <=>  up'/dn' < th/(100-th)  <=>  x > up/k - dn."""
    d = c.diff()
    up = float(d.clip(lower=0).ewm(alpha=0.5, adjust=False).mean().iloc[-1])
    dn = float((-d.clip(upper=0)).ewm(alpha=0.5, adjust=False).mean().iloc[-1])
    return float(c.iloc[-1]) - max(up / (th / (100 - th)) - dn, 0.0)


def open_risk(st: dict | None = None, us: bool | None = None) -> float:
    """Percent of the account the open plans lose if every stop (or disaster line) is hit; us picks one budget."""
    st = st or settings()
    ps = [p for p in load()["open"].values() if us is None or (p["kind"] in US_KINDS) == us]
    return sum(p["risk_usd"] for p in ps) / st["account"] * 100 if st["account"] else 0.0


STEPS: dict = {}  # symbol -> Pionex order size step (baseStep), filled by the radar from /common/symbols once a day


def qty(sym: str, px: float, notional: float) -> float:
    """Order size in base units, rounded down to the market's step (0 when the plan is too small to place)."""
    step = STEPS.get(sym, 0.0)
    q = notional / px if px > 0 else 0.0
    return round(math.floor(q / step) * step, 10) if step > 0 else q


def _q(p: dict) -> dict:
    """Attach the order size in base units."""
    p["qty"] = qty(p["sym"], p["entry"], p["notional"])
    return p


def resize(p: dict, scale: float = 1.0) -> dict:
    """Recompute a plan's position for the budget left right now (plans built in one pass are sized before any opens).
    scale: on top of the kind's own risk (0.5 while its live record is below the research)."""
    R = RSI2_NEWS if p["kind"] == "rsi2" and p.get("news") else EXPECT.get(key(p))
    if not R:
        return p
    us = p["kind"] in US_KINDS
    z = size(p["entry"], p["stop"], R["risk"] * scale, us=us, kind=p["kind"] if p["kind"] == "rsi2" else None, share=0.5 if p["kind"] == "rsi2" else 1.0)
    return _q({**p, **z})


def size(px: float, stop: float, risk_scale: float = 1.0, st: dict | None = None, us: bool = False, kind: str | None = None,
         share: float = 1.0) -> dict:
    """Position that loses risk_pct (x risk_scale) of the account at the stop, capped at max_pos_pct of the account and
    by what is left of the budget all open plans of the same class may risk together (heat_max for crypto, heat_us
    for US stock perps). share < 1 limits one kind to that part of its budget (frequent small-edge plans must not
    crowd out the rarer, stronger ones)."""
    st = st or settings()
    want = st["risk_pct"] * risk_scale
    used = open_risk(st, us)
    cap = st["heat_us"] if us else st["heat_max"]
    take, kcap = max(0.0, min(want, cap - used)), None
    if kind and share < 1:
        mine = sum(p["risk_usd"] for p in load()["open"].values() if p["kind"] == kind) / st["account"] * 100 if st["account"] else 0.0
        if cap * share - mine < take:  # this kind's own part of the budget is what binds
            take, kcap = max(0.0, cap * share - mine), cap * share
    dist = abs(px - stop) / px
    notional = min(st["account"] * take / 100 / dist, st["account"] * st["max_pos_pct"] / 100) if dist > 0 else 0.0
    gross = sum(p["notional"] for p in load()["open"].values())  # every open plan together stays within the account
    room = max(0.0, st["account"] * GROSS_MAX - gross)
    gross_cut = bool(notional > room + 0.005)
    notional = min(notional, room)
    return {"risk_usd": round(notional * dist, 2), "notional": round(notional, 2), "pct": notional / st["account"] if st["account"] else 0.0,
            "heat_used": used, "heat_max": cap, "heat_cut": bool(take < want - 1e-9) or gross_cut, "budget": "美股" if us else "加密", "kind_cap": kcap,
            "gross_cut": gross_cut}


def _stats(R: dict) -> dict:
    return {k: R[k] for k in ("name", "n", "win", "avg", "pf", "hold", "since", "universe")}


# ---------------------------------------------------------------- plans
def trend_grade(side: int, vr: float, dd90: float, rs30: float) -> str | None:
    """A: volume at least its 20-day average AND within 20% of the 90-day high; B: one of them; shorts (C) only on
    coins weaker than BTC over 30 days. None: no plan."""
    if side < 0:
        return "C" if rs30 <= 0 else None
    n = (vr >= 1.0) + (dd90 > -0.2)
    return "A" if n == 2 else "B" if n == 1 else None


def trend_plan(sym: str, name: str, grade: str, px: float, a: float, exit_px: float, st: dict | None = None) -> dict:
    """A fresh crypto trend signal. exit_px: the close that ends it (long: the highest of the three averages'
    break-even closes; short: the lowest), refreshed every day."""
    R = TREND[grade]
    side = R["side"]
    stop, risk = px - side * STOP_ATR * a, STOP_ATR * a
    return _q({"kind": "trend", "sym": sym, "name": name, "side": side, "grade": R["grade"], "why": R["why"], "entry": px,
            "stop": stop, "exit": exit_px, "tp": [{"r": k, "px": px + side * k * risk, "p": p} for k, p in R["hit"].items()],
            "atr": a, **size(px, stop, R["risk"], st), "stats": _stats(R)})


def rsi2_score(spy_r2: float, above200: float, r5a: float) -> int:
    """0-3: the market dipped too (SPY RSI(2) < 30), the stock is more than 6% above its 200-day, the 5-day drop is at
    least 2.5 ATR. Research r20b: 2-3 points +0.75% a trade (+0.55% over the stock's drift, t 9; 2005-15 +0.76%,
    2016-26 +0.73%), 0-1 points +0.12% (nothing over drift); out of sample 1995-2004 the same order."""
    return int(spy_r2 < 30) + int(above200 > 0.06) + int(r5a <= -2.5)


def rsi2_plan(sym: str, name: str, px: float, a: float, exit_px: float, news: bool = False, st: dict | None = None, score: int = 2,
              until: datetime | None = None) -> dict:
    """RSI(2) dip in an uptrend on a US stock perp: out at the first close above the prior session's high (exit_px, the
    signal day's high at first, then each day's).
    news: the dip came from a one-day drop of more than 2.5 ATR (no edge in the research). score: rsi2_score; only
    2-3 points and no news are plans, the rest is followed in the shadow book. until: the 20-session limit the research
    held them at most (r20e)."""
    R = RSI2_NEWS if news else RSI2 if score >= 2 else RSI2_WEAK
    stop = px - R["disaster_atr"] * a
    return _q({"kind": "rsi2", "sym": sym, "name": name, "side": 1, "grade": R["grade"], "entry": px, "stop": stop, "soft": True, "exit": exit_px,
            "ins_stop": px - INS_ATR * a, "news": news, "score": score, "tp": [], "atr": a,
            **({"until": until.isoformat(timespec="minutes")} if until else {}),
            **size(px, stop, R["risk"], st, us=True, kind="rsi2", share=0.5), "stats": _stats(R)})


def dip_score(vr: float, above200: float, btc_r2: float) -> int:
    """0-3: a quiet dip (volume under 0.8x its 20-day average), well above the 200-day (> 30%), BTC oversold too (RSI(2) < 10).
    Research r18: 0 points averaged -0.6% (-1.4% in 2022-26), 1 point +1.4%, 2 +2.2%, 3 +10.2%."""
    return int(vr < 0.8) + int(above200 > 0.3) + int(btc_r2 < 10)


def cdip_plan(sym: str, name: str, px: float, a: float, exit_px: float, until: datetime, st: dict | None = None, score: int = 2,
              limit_until: datetime | None = None) -> dict:
    """RSI(2) dip on a coin in an uptrend: out at the first close above exit_px, or after 10 days. score >= 2 is grade A
    (full risk, bought at the close), 1 is B (half risk, bought by a limit LIMIT_ATR under the close resting until
    limit_until: research r27b, better than the close in both halves for B, mixed for A). The disaster line (3 ATR) sizes
    the position; the order to place is an insurance stop INS_ATR under the entry."""
    R = CDIP if score >= 2 else CDIP_B
    pending = R["grade"] == "B" and limit_until is not None
    entry = px - LIMIT_ATR * a if pending else px
    stop = entry - R["disaster_atr"] * a
    p = {"kind": "cdip", "sym": sym, "name": name, "side": 1, "grade": R["grade"], "entry": entry, "stop": stop, "soft": True, "score": score,
         "ins_stop": entry - INS_ATR * a, "exit": exit_px, "until": until.isoformat(timespec="minutes"), "tp": [], "atr": a,
         **size(entry, stop, R["risk"], st), "stats": _stats(R)}
    if pending:
        p.update(pending=True, limit=entry, signal_px=px, limit_until=limit_until.isoformat(timespec="minutes"))
    return _q(p)


def pead_plan(sym: str, name: str, px: float, a: float, gap: float, until: datetime, st: dict | None = None, side: int = 1) -> dict:
    """Earnings gap: hold 15 sessions, out early only at a 2.5 ATR stop (side -1 only for the shadow book)."""
    stop = px - side * PEAD["stop_atr"] * a
    return _q({"kind": "pead", "sym": sym, "name": name, "side": side, "grade": PEAD["grade"], "entry": px, "stop": stop, "gap": gap,
            "until": until.isoformat(timespec="minutes"), "tp": [], "atr": a, **size(px, stop, PEAD["risk"], st, us=True), "stats": _stats(PEAD)})


def weekend_plan(sym: str, name: str, px: float, ref: float, ref_day: str, until: datetime, st: dict | None = None) -> dict:
    """Fade a stock perp's weekend move: target halfway back to Friday's close, stop if the move triples."""
    side = -1 if px > ref else 1
    move = px - ref
    stop = px + WEEKEND["stop"] * move
    return _q({"kind": "weekend", "sym": sym, "name": name, "side": side, "grade": WEEKEND["grade"], "entry": px, "ref": ref, "ref_day": ref_day,
            "stop": stop, "target": px - WEEKEND["tp"] * move, "until": until.isoformat(timespec="minutes"),
            "tp": [], **size(px, stop, WEEKEND["risk"], st, us=True), "stats": _stats(WEEKEND)})


def fmt(x: float) -> str:
    """Prices at a sensible precision: 80,114 / 2,328.4 / 101.26 / 1.288 / 0.07693."""
    a = abs(x)
    if a >= 10000:
        return f"{x:,.0f}"
    if a >= 10:
        return f"{x:,.{1 if a >= 1000 else 2}f}"
    return f"{x:.3f}" if a >= 1 else f"{x:.{max(2, 3 - int(math.floor(math.log10(a))))}f}" if a else "0"


def rule(p: dict) -> str:
    """What ends an open plan, in a few words, with today's levels."""
    if p.get("pending"):
        return f"限價 {fmt(p['limit'])} 掛單中，本地 {datetime.fromisoformat(p['limit_until']).astimezone():%m/%d %H:%M} 前有效"
    if p["kind"] == "trend":
        return f"收盤{'跌破' if p['side'] > 0 else '站上'} {fmt(p['exit'])} 出場、停損 {fmt(p['stop'])}"
    if p["kind"] in ("rsi2", "cdip"):
        return f"收盤站上 {fmt(p['exit'])} 出場" + (f"、{datetime.fromisoformat(p['until']).astimezone():%m/%d} 前" if p.get("until") else "")
    if p["kind"] == "pead":
        return f"{datetime.fromisoformat(p['until']).astimezone():%m/%d} 平倉、停損 {fmt(p['stop'])}"
    return f"停利 {fmt(p['target'])}、停損 {fmt(p['stop'])}、{datetime.fromisoformat(p['until']).astimezone():%m/%d %H:%M} 前平倉"


NATURE = {"trend": "勝率低、靠少數大賺：多數單小賠出場，賺錢的單要照規則抱住", "cdip": "勝率高、每筆小賺，偶爾會大跌",
          "rsi2": "勝率高、每筆小賺、持有約 3 天", "pead": "約一半會賺、靠少數大贏家", "weekend": "勝率高、每筆小賺；資料只有 14 個月，試驗中"}
WORST = {"cdip": 0.48, "rsi2": 0.36}  # worst research trades of the dips, which carry no near stop
# the dips' record by the exact score (crypto 2017-2026; US 2005-2026, 5-day exit): the grade lumps 2 and 3 together
SCORE_STATS = {"cdip": {1: (441, 0.644, 0.0136, None), 2: (318, 0.689, 0.0215, 0.0170), 3: (86, 0.744, 0.1024, 0.0317)},
               "rsi2": {2: (2826, 0.702, 0.0071, None), 3: (499, 0.697, 0.0097, None)}}


def _local(iso: str, f: str = "%m/%d %H:%M") -> str:
    return datetime.fromisoformat(iso).astimezone().strftime(f)


def _unit(p: dict) -> str:
    return "股" if p["sym"].endswith("X_USDT_PERP") else p["name"]


def _amount(p: dict) -> str:
    q = qty(p["sym"], p["entry"], p["notional"])
    size_ = f"{q:g} {_unit(p)}" if q > 0 else (f"約 {p['notional'] / p['entry']:.4g} {_unit(p)}" if p["entry"] else "")
    low = "（低於最小下單量）" if q <= 0 < p["notional"] and STEPS.get(p["sym"]) else ""
    return f"{size_}{low}（約 {p['notional']:,.0f} USDT，本金 {p['pct']:.0%}）"


def _full(p: dict) -> str:
    """Why the budget leaves this plan at zero size."""
    kc, bud = p.get("kind_cap"), p.get("budget", "加密")
    return ("進行中的計畫合計部位已達本金 100%（研究的帳戶不加槓桿）" if p.get("gross_cut")
            else f"這類訊號最多用{bud}額度的一半（{kc:.1f}%），已被進行中的同類計畫用完" if kc is not None
            else f"{bud}風險額度已滿（上限 {p.get('heat_max', 0):.0f}%，進行中的計畫已用 {p.get('heat_used', 0):.1f}%）")


def steps(p: dict) -> list:
    """The orders to place on Pionex, in order."""
    if not p["notional"]:
        return [f"這筆不下單：{_full(p)}，等其他部位出場"]
    side, kind, pend = p["side"], p["kind"], p.get("pending")
    act = "開多" if side > 0 else "開空"
    dist = lambda x: f"{x / p['entry'] - 1:+.1%}"
    out = [f"Pionex 永續合約 {p['sym']}，槓桿 1 倍"]
    out.append(f"掛限價{act}單 {fmt(p['limit'])}，{_amount(p)}，本地 {_local(p['limit_until'])} 前有效（研究上約六成會成交，成交或到期系統都會通知）"
               if pend else f"市價{act} {_amount(p)}")
    if kind in ("cdip", "rsi2"):
        out += [f"{'成交後' if pend else ''}掛保險止損單：觸發價 {fmt(p['ins_stop'])}（{dist(p['ins_stop'])}，5 倍 ATR），全部平倉；只防極端崩盤，平常不會碰到",
                "不掛止盈單：等系統的出場通知"]
    elif kind == "trend":
        out += [f"止損單：觸發價 {fmt(p['stop'])}（{dist(p['stop'])}，{STOP_ATR} 倍 ATR），全部平倉", "不掛止盈單：趨勢單靠少數大賺，等系統的出場通知"]
    elif kind == "pead":
        out += [f"止損單：觸發價 {fmt(p['stop'])}（{dist(p['stop'])}，2.5 倍 ATR），全部平倉", f"不掛止盈單：持有到本地 {_local(p['until'])} 收盤，系統會通知平倉"]
    else:
        out += [f"止盈限價單：{fmt(p['target'])}（回到偏離的一半）", f"止損單：觸發價 {fmt(p['stop'])}（{dist(p['stop'])}，偏離擴大到三倍）",
                f"都沒觸發就在本地 {_local(p['until'])}（美東週一 09:00 盤前）市價平倉，系統會通知"]
    return out


def title(p: dict) -> str:
    """Push title: the order in one line."""
    how = f"限價 {fmt(p['limit'])}" if p.get("pending") else f"市價 {fmt(p['entry'])}"
    stop = f"保險止損 {fmt(p['ins_stop'])}" if p.get("ins_stop") else f"止損 {fmt(p['stop'])}"
    return f"{'做多' if p['side'] > 0 else '做空'} {p['name']}｜{p['stats']['name']} {p['grade']} 級｜{how}｜{stop}"


def _exit(p: dict) -> str:
    side, kind = p["side"], p["kind"]
    if kind == "trend":
        return (f"日線收盤（每天本地 {_local(_utc_midnight(), '%H:%M')}）{'跌破' if side > 0 else '站上'} {fmt(p['exit'])}（20/50/100 日線"
                f"{'最高' if side > 0 else '最低'}者，每天更新）就市價全平。看收盤，不要改用盤中停損單（研究上每筆平均會從 +5.6% 掉到 +1.9%）；"
                "晚 8 小時才平倉平均只少約 0.3%")
    if kind == "cdip":
        return (f"第一個日線收盤（每天本地 {_local(_utc_midnight(), '%H:%M')}）站上 {fmt(p['exit'])}（5 日均線，每天更新）就市價全平，最多持有到本地 "
                f"{_local(p['until'])}。收盤時在睡覺的話醒來再平，晚 8 小時平均只少約 0.4%；預掛限價賣單反而會少一半以上")
    if kind == "rsi2":
        return (f"第一個收盤（美東 16:00）高於前一天最高價就市價全平（下一個收盤是 {fmt(p['exit'])}，每天更新），通常 3 天內"
                + (f"，最多持有到本地 {_local(p['until'])}（20 個交易日）" if p.get("until") else "") + "；預掛限價賣單研究上會少賺約四成")
    if kind == "pead":
        return f"持有 15 個交易日，本地 {_local(p['until'])} 收盤時市價全平；中途只有止損單會讓它出場，沒有固定停利"
    return "止盈、止損、週一 09:00 三者先到先出場"


def _risk(p: dict) -> str:
    st = settings()
    acct = st["account"] or 1.0
    if not p["notional"]:
        return f"這筆不下單（{_full(p)}）"
    if p.get("soft"):
        out = (f"倉位按災難線 {fmt(p['stop'])}（{p['stop'] / p['entry'] - 1:+.1%}，3 倍 ATR）計算：跌到那裡約虧 {p['risk_usd']:,.0f} USDT"
               f"（本金 {p['risk_usd'] / acct:.1%}），但不在那裡出場；保險止損觸發約虧 {p['notional'] * (1 - p['ins_stop'] / p['entry']):,.0f} USDT。"
               f"研究裡最差一筆虧 {WORST[p['kind']]:.0%}")
    else:
        out = f"打到止損約虧 {p['risk_usd']:,.0f} USDT（本金 {p['risk_usd'] / acct:.1%}）"
    if p.get("heat_cut"):
        out += "；" + ("進行中的計畫合計部位已接近本金 100%" if p.get("gross_cut") else
                      f"這類訊號最多用{p.get('budget', '加密')}額度的一半" if p.get("kind_cap") is not None else
                      f"{p.get('budget', '加密')}風險額度只剩 {p.get('heat_max', 0) - p.get('heat_used', 0):.1f}%") + "，已縮小"
    if p.get("live_cut"):
        out += "；實戰表現低於研究，這筆風險自動減半，恢復後回到正常"
    if p.get("promoted"):
        out += f"；這類訊號原本被濾網擋下（{SHADOW.get(p['promoted'], p['promoted'])}），實戰證據顯示最近表現好，依規則改為半倉放行"
    fa = p.get("fund_ann")
    if fa is not None and abs(fa) >= 0.15:  # funding is paid by the side it favours; research assumed far less
        days = p["stats"]["hold"] * (1.4 if p["kind"] in US_KINDS else 1.0)
        out += (f"；資金費率目前年化 {fa:+.0%}（{'多' if fa > 0 else '空'}單付費），持有約 {days:.0f} 天"
                f"{'要付' if fa * p['side'] > 0 else '可收'}約 {abs(fa) * days / 365:.1%}")
    if (lev := max_leverage(p)) > 1:
        out += f"；槓桿只改變保證金：數量照上面不要變，開到 {lev}X 時強平價仍在止損之外，再高就會比止損先被強平"
    book = load()["open"]  # everything open, this plan included
    others = [x for s_, x in book.items() if s_ != p["sym"]]
    gross = sum(x["notional"] for x in others) + p["notional"]
    risk = sum(x["risk_usd"] for x in others) + p["risk_usd"]
    return out + f"。加上這筆，進行中的計畫合計部位 {gross:,.0f} USDT（本金 {gross / acct:.0%}），全部打到停損約虧 {risk:,.0f} USDT（{risk / acct:.1%}）"


def _why(p: dict) -> str:
    side, kind = p["side"], p["kind"]
    if kind == "trend":
        return f"20/50/100 日線全部翻{'多' if side > 0 else '空'}、BTC 在 200 日線{'上' if side > 0 else '下'}；{p['why']}"
    if kind == "cdip":
        return (f"多頭中的急跌：RSI(2) < 5、仍在 200 日線上、BTC 也在 200 日線上；符合 {p.get('score', 0)} 項加分條件（縮量、比 200 日線高 30% 以上、BTC 也超跌）"
                + ("" if p["grade"] == "A" else "，所以是 B 級：倉位減半、用限價單買在收盤價下方（研究上 B 級這樣買比收盤價買好）"))
    if kind == "rsi2":
        return (f"單日暴跌超過 2.5 倍 ATR（{'當天：' + p['news_why'] if p.get('news_why') else '事件檔沒有找到當天的申報或報導'}）造成的超跌，歷史上沒有優勢" if p.get("news") else
                f"RSI(2) < 5、仍在 200 日線上、SPY 在 200 日線上；符合 {p.get('score', 2)} 項加分條件（大盤也超賣、高於 200 日線 6% 以上、5 日跌幅達 2.5 倍 ATR）。"
                "0–1 項的歷史上扣成本後沒有優勢，所以不通知")
    if kind == "pead":
        return f"財報後開盤跳空 {p['gap']:+.1%}（≥10%，或股價在 60 日線上時 ≥7%）：大幅跳空後股價通常會往同方向再走幾週"
    return (f"比 {p['ref_day']} 收盤 {fmt(p['ref'])} {'高' if side < 0 else '低'} {abs(p['entry'] / p['ref'] - 1):.1%}，"
            "週末沒有真實股市可對照，這種偏離到週一盤前平均回吐約四成")


def _accuracy(p: dict) -> str:
    s = p["stats"]
    out = f"{s['since']}，{s['universe']}共 {s['n']:,} 筆：勝率 {s['win']:.0%}、平均每筆 {s['avg']:+.2%}" + (f"、獲利因子 {s['pf']:.1f}" if s.get("pf") else "")
    if (rc := RECENT.get(key(p))) and not p.get("news"):
        out += f"；2022 年後 {rc[0]:,} 筆：勝率 {rc[1]:.0%}、平均 {rc[2]:+.2%}"
        if key(p) == "trendB":
            out += ("（近年單筆期望接近零，保留是因為整體帳戶模擬加上它比較好：分散、多抓到大行情；收盤後超過 8 小時才看到就跳過，"
                    "晚進場會轉成負的）")
    out += f"；{NATURE.get(p['kind'], '')}"
    if p.get("tp"):  # how far trend trades travelled before their exit
        out += "。歷史上價格曾走到 " + "、".join(f"+{t['r']}R（{fmt(t['px'])}）的比例 {t['p']:.0%}" for t in p["tp"])
    if (ss := SCORE_STATS.get(p["kind"], {}).get(p.get("score"))) and not p.get("news"):
        n, win, avg, recent = ss
        out += f"。這次符合 {p['score']} 項：歷史 {n:,} 筆，勝率 {win:.0%}、平均 {avg:+.2%}" + (f"（2022 年後 {recent:+.2%}）" if recent is not None else "")
    if (mk := MARKET.get(key(p))) and not p.get("news"):  # the same rules on the market's last year (radar.market_record)
        out += f"。近一年市場回放 {mk['n']} 筆：勝率 {mk['win']:.0%}、平均 {mk['avg']:+.2%}" + ("，低於研究範圍" if mk.get("weak") else "")
    live = record()["record"].get(key(p), {})
    if live.get("n", 0) >= 5:  # what this signal has done since the app started following it
        out += f"。實戰 {live['n']} 筆：勝率 {live['win']:.0%}、平均 {live['avg']:+.2%}{'，低於研究預期' if live.get('alarm') else ''}"
    return out


def _utc_midnight() -> str:
    t = datetime.now(ZoneInfo("UTC")) + timedelta(days=1)
    return t.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()


HORIZON = {"trend": "中線單（多數幾天內出場，賺錢的會抱數週）", "cdip": "短線單（約 4 天）", "rsi2": "短線單（約 3 天）",
           "pead": "波段單（15 個交易日）", "weekend": "超短線單（到週一盤前）"}


def risk_label(p: dict) -> str:
    """低／中／高風險 by what the stop costs the account."""
    r = p["risk_usd"] / (settings()["account"] or 1.0)
    return "低風險" if r < 0.0125 else "中風險" if r < 0.025 else "高風險"


def _stop_px(p: dict) -> float:
    """The stop order actually placed: the dips' insurance stop, the others' stop."""
    return p.get("ins_stop") or p["stop"]


def max_leverage(p: dict) -> int:
    """Highest leverage whose isolated-margin liquidation still sits beyond the stop order with room to spare, for the
    same quantity (leverage only changes the margin, not the risk)."""
    d = abs(_stop_px(p) / p["entry"] - 1)
    return int(max(1, min(10, 1 / (1.2 * d + 0.01)))) if d > 0 else 1


def order_lines(p: dict) -> list:
    """The order in the familiar signal-card format: pair, side/leverage, entry, take-profit, stop, size."""
    side, kind, pend = p["side"], p["kind"], p.get("pending")
    us = p["sym"].endswith("X_USDT_PERP")
    base = p["sym"].split("_")[0]
    pair = f"{base} / USDT（Pionex {'美股' if us else ''}永續合約{'，追蹤 ' + p['name'] if us else ''}）"
    lev = max_leverage(p)
    lev_txt = "1X" + (f"，最高可用 {lev}X" if lev > 1 else "")
    entry = (f"限價 {fmt(p['limit'])}（本地 {_local(p['limit_until'])} 前有效，約六成會成交）" if pend else f"市價 {fmt(p['entry'])}")
    dist = lambda x: f"{x / p['entry'] - 1:+.1%}"
    if kind == "trend":
        tp_ = (f"不掛單，日線收盤{'跌破' if side > 0 else '站上'} {fmt(p['exit'])} 才平（每天更新）"
               + (f"；參考 +{p['tp'][0]['r']}R {fmt(p['tp'][0]['px'])}（{p['tp'][0]['p']:.0%} 會到）" if p.get("tp") else ""))
    elif kind == "cdip":
        tp_ = f"不掛單，日線收盤站上 {fmt(p['exit'])} 就平（5 日均線，每天更新）"
    elif kind == "rsi2":
        tp_ = f"不掛單，收盤高於前一天最高價就平（下一個收盤是 {fmt(p['exit'])}，每天更新）"
    elif kind == "pead":
        tp_ = f"不掛單，持有到本地 {_local(p['until'])} 收盤平倉"
    else:
        tp_ = f"{fmt(p['target'])}（掛限價單，回到偏離的一半）"
    sl = _stop_px(p)
    sl_ = (f"{fmt(sl)}（{dist(sl)}，保險止損{'，成交後再掛' if pend else ''}；只防極端崩盤，倉位另按災難線 {fmt(p['stop'])} 計算）" if p.get("ins_stop")
           else f"{fmt(sl)}（{dist(sl)}）")
    return [f"幣對：{pair}", f"方向/槓桿：{'做多' if side > 0 else '做空'}（{lev_txt}）", f"開倉價格：{entry}", f"止盈價格：{tp_}",
            f"止損價格：{sl_}", f"數量：{_amount(p)}" if p["notional"] else f"數量：這筆不下單（{_full(p)}）"]


def text(p: dict) -> str:
    """The plan as an order ticket: the order card first (pair, side and leverage, entry, take-profit, stop, size), then
    how it ends, the risk, why, and how often it worked."""
    s, side = p["stats"], p["side"]
    head = (f"【{'做多' if side > 0 else '做空'} {p['name']}】{s['name']} {p['grade']} 級｜{risk_label(p) if p['notional'] else '不下單'}"
            f"{HORIZON.get(p['kind'], '')}｜證據{EVIDENCE.get(key(p), '中')}")
    if p.get("late"):  # found hours after the close (the server or the computer was asleep)
        cost = (f"趨勢單每晚 1 小時平均少約 0.05%，晚 {p['late']:.0f} 小時約少 {0.05 * p['late']:.1f}%" if p["kind"] == "trend"
                else "美股超賣收盤後 9 小時內在合約進場都沒有變差" if p["kind"] == "rsi2"
                else "財報跳空拖到收盤才進場，平均每筆少約 1.5–3%，但仍是正的" if p["kind"] == "pead" else "超跌單晚到隔天收盤前進場都沒有變差")
        when = "開盤時就出現，" if p["kind"] == "pead" else "收盤時就出現，"
        head += f"\n晚到：訊號在{when}{p['late']:.0f} 小時後才偵測到，進場改用現價、停損與出場不變，數量照現價重算（研究上{cost}）"
    if p.get("watch_only"):  # followed for reference only: no orders
        lines = [head, f"參考價位（研究不建議下單）：進場 {fmt(p['entry'])}、止損 {fmt(p['stop'])}（{p['stop'] / p['entry'] - 1:+.1%}）"]
    else:
        lines = [head] + order_lines(p) + ["────"]
    lines += [f"出場：{_exit(p)}", f"風險：{_risk(p)}", f"依據：{_why(p)}", f"準確度：{_accuracy(p)}"]
    return "\n".join(lines)


def close_title(r: dict, word: str) -> str:
    return f"平倉 {r['name']}｜{word}｜{r['ret']:+.1%}"


def _pair(p: dict) -> str:
    return f"{p['sym'].split('_')[0]} / USDT"


def close_text(r: dict, reason: str, auto: bool = False) -> str:
    """The closing order for a finished plan, and its result, in the signal-card format."""
    q = qty(r["sym"], r["entry"], r["notional"])
    act = f"市價{'賣出' if r['side'] > 0 else '買回'}全部 {q:g} {_unit(r)}"
    order = (f"如果有掛{'止盈' if r['why'] == 'tp' else '止損'}單，Pionex 已自動平倉；沒有的話請{act}" if auto
             else f"{act}，並取消還掛著的止損／止盈單")
    return "\n".join([f"【平倉 {r['name']}・{r['stats']['name']}】", f"幣對：{_pair(r)}", f"動作：{order}", f"平倉價格：{fmt(r['exit_px'])}",
                      f"原因：{reason}",
                      f"結果：{fmt(r['entry'])} → {fmt(r['exit_px'])}，{r['ret']:+.2%}（約 {r['notional'] * r['ret']:+,.1f} USDT，含手續費與資金費），持有 {r['days']:.1f} 天"])


def fill_text(p: dict) -> str:
    return "\n".join([f"【成交 {p['name']}・{p['stats']['name']} {p['grade']} 級】", f"幣對：{_pair(p)}",
                      f"開倉價格：限價 {fmt(p['limit'])}（價格已經到過，買單應已成交 {qty(p['sym'], p['entry'], p['notional']):g} {_unit(p)}）",
                      f"止損價格：{fmt(p['ins_stop'])}（現在掛保險止損單，全部平倉）", f"止盈價格：{order_lines(p)[3].split('：', 1)[1]}",
                      f"出場：{_exit(p)}"])


def cancel_text(p: dict, reason: str) -> str:
    return "\n".join([f"【取消 {p['name']}・{p['stats']['name']} {p['grade']} 級】", f"幣對：{_pair(p)}",
                      f"動作：到 Pionex 取消 {fmt(p['limit'])} 的限價買單", f"原因：{reason}", "這筆沒有成交，不計入成績"])


# ---------------------------------------------------------------- following the plans
_D: dict | None = None  # in memory; written to FILE on every open/close/update and at most once a minute otherwise
_SAVED = [0.0]


_BAK = [0.0]


def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def load() -> dict:
    """The plan book. A file that will not parse (a power cut mid-write) is kept aside as plans.bad-<time> and the
    hourly copy (plans.bak) is used instead: the live record is never silently replaced by an empty book."""
    global _D
    with LOCK:
        if _D is None:
            _D = _read(FILE)
            if _D is None:
                if FILE.exists():
                    FILE.replace(FILE.with_suffix(f".bad-{int(time.time())}"))
                _D = _read(FILE.with_suffix(".bak")) or {"open": {}, "closed": []}
        return _D


def save():
    with LOCK:
        DIR.mkdir(exist_ok=True)
        FILE.parent.mkdir(parents=True, exist_ok=True)
        if FILE.exists() and time.time() - _BAK[0] >= 3600:
            shutil.copy2(FILE, FILE.with_suffix(".bak"))
            _BAK[0] = time.time()
        tmp = FILE.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(load(), ensure_ascii=False))
            fh.flush()
            os.fsync(fh.fileno())  # on disk before the rename: a crash leaves the old book or the new one, never half
        os.replace(tmp, FILE)
        _SAVED[0] = time.time()


def _book(shadow: bool) -> tuple:
    return ("shadow", "shadow_closed") if shadow else ("open", "closed")


def get_open(sym: str, shadow: bool = False) -> dict | None:
    return load().get(_book(shadow)[0], {}).get(sym)


def open_plan(p: dict, now: float | None = None, shadow: str | None = None) -> bool:
    """Start following a plan; one open plan per market. shadow: the reason a filter turned the signal down; such
    plans are followed by the same rules in a separate book so the filters keep being tested on new data. A live plan
    are followed by the same rules in a separate book so the filters keep being tested on new data. The learning rules
    (route) decide live or shadow and the size before this is called."""
    with LOCK:
        d = load()
        book = d.setdefault(_book(bool(shadow))[0], {})
        if p["sym"] in book or (shadow and p.get("day") and any(x["sym"] == p["sym"] and x.get("day") == p["day"] and x.get("shadow") == shadow
                                                                for x in d.get("shadow_closed", []))):
            return False  # one plan per market; a restart re-running the day must not follow the same shadow signal twice
        book[p["sym"]] = {**p, "t": datetime.fromtimestamp(now or time.time(), ZoneInfo("UTC")).isoformat(timespec="seconds"),
                          "best": p["entry"], "worst": p["entry"], **({"shadow": shadow} if shadow else {})}
        save()
        return True


def update(sym: str, shadow: bool = False, **kw):
    with LOCK:
        book = load().get(_book(shadow)[0], {})
        if sym in book:
            book[sym].update(kw)
            save()


def close_plan(sym: str, px: float, why: str, now: float | None = None, shadow: bool = False) -> dict | None:
    with LOCK:
        d = load()
        ob, cb = _book(shadow)
        p = d.get(ob, {}).pop(sym, None)
        if not p:
            return None
        t1 = datetime.fromtimestamp(now or time.time(), ZoneInfo("UTC"))
        if p.get("pending"):  # the limit never filled: no trade, kept apart (live and shadow separately) for the fill rate
            rec = {**p, "why": why, "ret": None, "closed": t1.isoformat(timespec="seconds"), "cancelled": True}
            k_ = "shadow_unfilled" if shadow else "unfilled"
            d[k_] = (d.get(k_, []) + [rec])[-300:]
            save()
            return rec
        days = (t1 - datetime.fromisoformat(p["t"])).total_seconds() / 86400
        # funding at the rate seen at entry, paid by the side it favours (the research returns are net of funding too)
        ret = p["side"] * (px / p["entry"] - 1) - COST[p["kind"]] - p["side"] * (p.get("fund_ann") or 0.0) * days / 365
        rec = {**p, "exit_px": px, "why": why, "ret": ret, "closed": t1.isoformat(timespec="seconds"), "days": days}
        d[cb] = (d.get(cb, []) + [rec])[-500:]
        save()
        return rec


def check(q: dict, now: float | None = None) -> list:
    """Stops (the dips' insurance stop too), targets, time exits and resting buy limits against live mids {sym: mid},
    in both books. Returns this pass's events: closed plans (why stop / tp / time), limits that filled (why "fill", still
    open) and limits that expired (why "nofill", cancelled: no trade). Shadow ones carry their "shadow" reason."""
    now = now or time.time()
    hits, seen_before = [], {}
    with LOCK:
        for shadow in (False, True):
            for sym, p in load().get(_book(shadow)[0], {}).items():
                px = q.get(sym)
                if not px:
                    continue
                seen_before[(shadow, sym)] = prev = p.get("seen") or datetime.fromisoformat(p["t"]).timestamp()
                if now - prev > GAP_S:  # nobody priced it meanwhile: catch_up replays the candles of [gap_from, gap_to]
                    p["gap_from"], p["gap_to"] = p.get("gap_from", prev), now
                p["seen"] = now
                if p.get("pending"):  # a resting buy limit: filled once the price trades at it, cancelled when it expires
                    if px <= p["limit"]:
                        p.update(pending=False, entry=p["limit"], best=p["limit"], worst=min(px, p["limit"]),
                                 t=datetime.fromtimestamp(now, ZoneInfo("UTC")).isoformat(timespec="seconds"), filled=True)
                        hits.append((sym, px, "fill", shadow))
                    elif now >= datetime.fromisoformat(p["limit_until"]).timestamp():
                        hits.append((sym, px, "nofill", shadow))
                    continue
                if p["side"] * (px - p["best"]) > 0:
                    p["best"] = px
                elif p["side"] * (px - p["worst"]) < 0:
                    p["worst"] = px
                if p.get("ins_stop") and px <= p["ins_stop"]:  # the dips' insurance stop order
                    hits.append((sym, px, "stop", shadow))
                elif not p.get("soft") and p["side"] * (px - p["stop"]) <= 0:
                    hits.append((sym, px, "stop", shadow))
                elif p.get("target") and p["side"] * (px - p["target"]) >= 0:
                    hits.append((sym, px, "tp", shadow))
                elif p.get("until") and now >= datetime.fromisoformat(p["until"]).timestamp():
                    hits.append((sym, px, "time", shadow))
        if (load()["open"] or load().get("shadow")) and now - _SAVED[0] >= 60:
            save()  # best / worst prices
        if any(h[2] == "fill" for h in hits):
            save()
    out = []
    for sym, px, why, sh in hits:
        if why == "fill":  # still open: reported so the user can place the insurance stop
            if p := load()[_book(sh)[0]].get(sym):
                out.append({**p, "why": "fill"})
        elif r := close_plan(sym, fill_px(load()[_book(sh)[0]].get(sym), px, why, now - seen_before.get((sh, sym), 0.0) <= 120), why, now, sh):
            out.append(r)
    return out


def fill_px(p: dict | None, px: float, why: str, watched: bool = False) -> float:
    """Where the order the plan told the user to rest would have filled. A stop order: at the first price past the stop
    when the radar was watching (a jump through it fills below it), at the stop itself when the radar was not (asleep or
    restarting: the resting order filled near its level, not at whatever price shows up on waking). A take-profit limit
    at its target. Time exits are market orders at the observed price."""
    if not p:
        return px
    if why == "stop":
        if watched:
            return px
        return p.get("ins_stop") if p.get("ins_stop") and px <= p["ins_stop"] else p["stop"]
    if why == "tp" and p.get("target"):
        return p["target"]
    return px


def gaps() -> list:
    """(shadow, sym, gap_from, gap_to) of the plans that went unwatched (server down, Mac asleep, network out) and
    have not been replayed yet: check() marks the gap when pricing resumes, catch_up replays its candles."""
    with LOCK:
        return [(sh, sym, p["gap_from"], p["gap_to"]) for sh in (False, True) for sym, p in load().get(_book(sh)[0], {}).items()
                if "gap_from" in p]


def catch_up(bars: dict, now: float | None = None) -> list:
    """Replay the candles of each plan's unwatched gap (gaps()): {(shadow, sym): (span, [(t, o, h, l, c), ...])}, t the
    candle's start in seconds, oldest first; candles outside the gap are ignored. What the orders resting on Pionex did
    meanwhile: a buy limit fills at its price, a stop order at its level (at the open of a candle that opened past it),
    a take-profit at its target; a candle touching both counts as the stop. Expiries and time exits are left to
    check() at the live price. Returns check()'s events, marked "offline"."""
    hits = []
    with LOCK:
        d = load()
        for (shadow, sym), (span, rows) in bars.items():
            p = d.get(_book(shadow)[0], {}).get(sym)
            if not p:
                continue
            start = max(p.pop("gap_from", 0.0), datetime.fromisoformat(p["t"]).timestamp())  # never before the entry
            end = p.pop("gap_to", now or time.time())
            for t, o, h, l, c in rows:
                if t + span <= start or t >= end:
                    continue
                if p.get("pending"):
                    if t >= datetime.fromisoformat(p["limit_until"]).timestamp():
                        break  # expired before any touch: check() cancels it
                    if l > p["limit"]:
                        continue
                    p.update(pending=False, entry=p["limit"], best=p["limit"], worst=p["limit"], filled=True, offline=True,
                             t=datetime.fromtimestamp(t, ZoneInfo("UTC")).isoformat(timespec="seconds"))
                    hits.append((sym, p["limit"], "fill", shadow, t))
                side, ins, tgt = p["side"], p.get("ins_stop"), p.get("target")
                stop = None if p.get("soft") else p["stop"]
                if ins and l <= ins:
                    hits.append((sym, min(o, ins), "stop", shadow, t))
                    break
                if stop is not None and (l <= stop if side > 0 else h >= stop):
                    hits.append((sym, min(o, stop) if side > 0 else max(o, stop), "stop", shadow, t))
                    break
                if tgt and (h >= tgt if side > 0 else l <= tgt):
                    hits.append((sym, tgt, "tp", shadow, t))
                    break
                p["best"] = max(p["best"], h) if side > 0 else min(p["best"], l)
                p["worst"] = min(p["worst"], l) if side > 0 else max(p["worst"], h)
        save()
    out, closed = [], {(h[0], h[3]) for h in hits if h[2] != "fill"}
    for sym, px, why, sh, t in hits:
        if why == "fill":  # filled and closed in the same gap: one event, the close (its record shows the entry)
            if (sym, sh) not in closed and (p := load()[_book(sh)[0]].get(sym)):
                out.append({**p, "why": "fill", "offline": True})
        else:
            update(sym, sh, offline=True)
            if r := close_plan(sym, px, why, t, sh):
                out.append(r)
    return out


def key(p: dict) -> str:
    return f"{p['kind']}{p['grade']}" if p["kind"] in ("trend", "cdip") else p["kind"]


EXPECT = {"trendA": TREND["A"], "trendB": TREND["B"], "cdipA": CDIP, "cdipB": CDIP_B, "rsi2": RSI2, "pead": PEAD,
          "weekend": WEEKEND}  # shorts: shadow only
# since 2022 (research/r29_recent_stats.py): (n, win, avg). The long-run averages overstate the faded ones, so tickets
# show both and the live record is judged against these (the weekend fade's data is all recent).
MARKET: dict = {}  # radar.market_record's rows by signal key: the live rules on the market's last year, set weekly
RECENT = {"trendA": (951, 0.271, 0.0686), "trendB": (974, 0.204, 0.0051), "cdipA": (183, 0.645, 0.0192), "cdipB": (271, 0.638, 0.0159),
          "rsi2": (755, 0.689, 0.0081), "pead": (214, 0.491, 0.0222)}


SHADOW = {"nograde": "趨勢做多：量與高點都不符", "regime": "趨勢訊號：逆 BTC 大盤", "short": "趨勢做空（帳戶研究：拉低表現）", "strong": "做空：比 BTC 強的幣",
          "soft": "美股超跌：RSI(2) 5 到 10", "spydown": "美股超跌：SPY 在 200 日線下", "btcdown": "加密超跌：BTC 在 200 日線下",
          "stale": "收盤後太晚才偵測到（未通知）", "busy": "同一市場已有計畫", "pead_weak": "財報跳空 7–10%、股價在 60 日線下",
          "pead_down": "財報向下跳空（做空）", "btcweak": "趨勢做多 B 級：BTC 本身偏空", "dipweak": "加密超跌 0 分：爆量、貼近 200 日線、BTC 沒跌",
          "rsiweak": "美股超賣 0–1 分：大盤沒跌、貼近 200 日線、5 日跌幅淺", "news": "美股超賣：單日暴跌超過 2.5 倍 ATR（財報或新聞）", "spread": "週末回歸：盤口價差太寬（> 0.3%）",
          "full": "風險額度已滿（未通知）", "pead_eve": "財報後當晚就進場（試驗中）", "paused": "實戰表現暫停中（只在背景追蹤）"}


# the live grade each filter protects: if the filtered signals do better than it, the filter is costing money
VERSUS = {"nograde": "trendB", "regime": "trendB", "btcweak": "trendB", "dipweak": "cdipB", "btcdown": "cdipB", "soft": "rsi2",
          "spydown": "rsi2", "rsiweak": "rsi2", "news": "rsi2", "pead_weak": "pead", "pead_eve": "pead", "spread": "weekend"}


def _card(p: dict) -> str:
    """The order card with today's levels, for the page's copy button (never fails the record)."""
    try:
        head = f"{'做多' if p['side'] > 0 else '做空'} {p['name']}｜{p['stats']['name']} {p['grade']} 級"
        return "\n".join([head] + order_lines(p))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return ""


# What the learning rules judge each kind against, mean and sd from one sample: the live rules as research r30 runs them,
# entries since 2022 (research/r42). The old pairing (since-2022 mean, long-run sd) understated RSI(2)'s spread (0.0365
# against 0.0505), so ordinary noise halved it in 62% of two-year null runs; B dips' RECENT predates their limit entry.
LEARN_EXPECT = {"trendA": (0.0686, 0.4811), "trendB": (0.0051, 0.1706), "cdipA": (0.0187, 0.0734), "cdipB": (0.0401, 0.0695),
                "rsi2": (0.0071, 0.0505), "pead": (0.0215, 0.1391)}


def expect(version: int | None = None) -> dict:
    """(mean, sd) per kind for the learning rules: version 0 keeps the old rule's numbers, later versions LEARN_EXPECT
    (the weekend fade, absent from r30, keeps its own research numbers)."""
    if (learn.ACTIVE if version is None else version) == 0:
        return {k: (RECENT.get(k, (0, 0, R["avg"]))[2], R["sd"]) for k, R in EXPECT.items()}
    return {k: LEARN_EXPECT.get(k, (R["avg"], R["sd"])) for k, R in EXPECT.items()}


def learn_trades(d: dict | None = None) -> list:
    """Every closed plan of both books as the learning rules see it."""
    d = d or load()
    out = []
    for book, shadow in (("closed", False), ("shadow_closed", True)):
        for c in d.get(book, []):
            if c.get("ret") is not None and c.get("closed") and c.get("kind"):
                out.append(learn.Trade(key(c), c["ret"], datetime.fromisoformat(c["closed"]), reason=c.get("shadow") if shadow else None,
                                       promoted=None if shadow else c.get("promoted"), pct=c.get("pct") or 0.1))
    return out


def learn_state(d: dict | None = None) -> dict:
    """The active learning rules over the whole book: each kind's state, each filter's, and every change with its reason."""
    return learn.fold(learn_trades(d), expect(), VERSUS)


def route(p: dict, shadow: str | None = None) -> tuple:
    """A plan about to open, through the learning rules: (plan, shadow reason or None for live). A paused kind goes to
    the shadow book; a kind at half opens at half its risk; a promoted filter's signal opens live at half its risk."""
    st = learn_state()
    if shadow is None:
        s = st["kinds"].get(key(p), "full")
        if s == "paused":
            return p, learn.PAUSED
        return ({**resize(p, 0.5), "live_cut": True}, None) if s == "half" else (p, None)
    if st["filters"].get(shadow):
        return {**resize(p, 0.5), "promoted": shadow}, None
    return p, shadow


def record() -> dict:
    """Open plans, the latest closed ones, the live record of each kind next to what the research expects, and the
    shadow record of the signals the filters turned down."""
    d = load()
    stat = lambda xs: {"n": len(xs), "win": sum(x > 0 for x in xs) / len(xs) if xs else None, "avg": sum(xs) / len(xs) if xs else None}
    ex = expect()
    rec = {k: {"key": k, "name": f"{R['name']} {R['grade']} 級" if k.startswith(("trend", "cdip")) else R["name"], **stat([c["ret"] for c in d["closed"] if key(c) == k]),
               "exp_win": RECENT.get(k, (0, R["win"]))[1], "exp_avg": ex[k][0], "sd": ex[k][1]} for k, R in EXPECT.items()}
    ls = learn_state(d)
    for k, r in rec.items():  # the learning rules' state: half while the record is below what bad luck explains, or paused
        r["state"] = ls["kinds"].get(k, "full")
        r["alarm"] = r["state"] != "full"
        if r["n"]:  # where 95% of live averages land if the signal still works as researched
            r["band"] = [r["exp_avg"] - 1.96 * r["sd"] / math.sqrt(r["n"]), r["exp_avg"] + 1.96 * r["sd"] / math.sqrt(r["n"])]
    sc = d.get("shadow_closed", [])
    shadow = {k: {"name": nm, **stat([c["ret"] for c in sc if c.get("shadow") == k]), "open": sum(1 for p in d.get("shadow", {}).values() if p.get("shadow") == k)}
              for k, nm in SHADOW.items()}
    for k, r in shadow.items():  # a filter whose rejects beat what the signal it protects is expected to make, beyond luck
        xs = [c["ret"] for c in sc if c.get("shadow") == k]
        if k in VERSUS and len(xs) >= 20:  # judged against the same since-2022 expectation as the live alarm
            sd = math.sqrt(sum((x - r["avg"]) ** 2 for x in xs) / (len(xs) - 1))
            r["versus"], r["exp_avg"] = rec[VERSUS[k]]["name"], rec[VERSUS[k]]["exp_avg"]
            r["flag"] = r["avg"] - 1.645 * sd / math.sqrt(len(xs)) > r["exp_avg"]
    st = settings()
    # following every plan at its suggested size: realized USDT from closed plans (open ones are marked on the page)
    realized = sum(c.get("notional", 0.0) * c["ret"] for c in d["closed"])
    acct = {"start": st["account"], "realized": realized, "n": len(d["closed"]),
            "since": min([x["t"] for x in [*d["closed"], *d["open"].values()] if x.get("t")], default=None)}
    rules = learn.RULES[ls["version"]]
    lrn = {"version": ls["version"], "note": rules.note, "kinds": ls["kinds"], "filters": ls["filters"], "events": ls["events"][-30:]}
    return {"open": [{**p, "card": _card(p)} for p in d["open"].values()], "closed": d["closed"][-60:][::-1], "record": rec, "shadow": shadow, "account": acct, "learn": lrn,
            "heat": {"used": open_risk(st, False), "max": st["heat_max"], "us_used": open_risk(st, True), "us_max": st["heat_us"],
                     "risk_pct": st["risk_pct"]}}


def monday_0900(now: datetime) -> datetime:
    """The coming Monday 09:00 New York (the weekend trade's time exit)."""
    t = now.astimezone(ET)
    days = (7 - t.weekday()) % 7 or 7
    return (t + timedelta(days=days)).replace(hour=9, minute=0, second=0, microsecond=0)


def weekend_window(now: datetime) -> bool:
    """Saturday 12:00 to Sunday 17:00 New York: the perp trades, the stock does not, and futures are shut."""
    t = now.astimezone(ET)
    return (t.weekday() == 5 and t.hour >= 12) or (t.weekday() == 6 and t.hour < 17)


# ---------------------------------------------------------------- the rules replayed on one market, for the chart
def pead_history(f: pd.DataFrame, reports) -> list:
    """Past earnings gaps on a US stock's daily bars (columns o h l c, dates) by the live rule: a report between the
    prior close and the open, an opening gap of 10% or more (7% while the prior close was above its 60-day average),
    bought at the open, out after 15 sessions or at the 2.5 ATR stop (at the open when a session opens below it);
    research costs. reports: report times (aware datetimes). Trades still open at the data end are left out."""
    f = f.dropna(subset=["o", "c"])
    if len(f) < 80 or not reports:
        return []
    o, h, l, c = (f[k].to_numpy(float) for k in ("o", "h", "l", "c"))
    a = _atr_series(pd.DataFrame({"High": f.h, "Low": f.l, "Close": f.c})).to_numpy()
    rep = sorted(r.astimezone(ET) for r in reports)
    out, n = [], len(c)
    for k in range(61, n - PEAD["days"]):
        prev_close = datetime.combine(f.index[k - 1].date(), datetime.min.time()).replace(hour=16, tzinfo=ET)
        open_t = datetime.combine(f.index[k].date(), datetime.min.time()).replace(hour=9, minute=30, tzinfo=ET)
        if not any(prev_close <= r <= open_t for r in rep):
            continue
        gap = o[k] / c[k - 1] - 1
        if not (gap >= 0.10 or (gap >= 0.07 and c[k - 1] > c[k - 60:k].mean())) or not a[k - 1] == a[k - 1]:
            continue
        stop, j, px, why = o[k] - PEAD["stop_atr"] * a[k - 1], k + PEAD["days"] - 1, c[k + PEAD["days"] - 1], "time"
        for m in range(k, k + PEAD["days"]):
            if m > k and o[m] <= stop:
                px, j, why = o[m], m, "stop"
                break
            if l[m] <= stop:
                px, j, why = stop, m, "stop"
                break
        out.append({"t0": int(f.index[k].value // 10 ** 6), "gap": gap, "ret": px / o[k] - 1 - COST["pead"], "why": why})
    return out


def weekend_trade(bars: dict, ref: float, monday: datetime) -> dict | None:
    """The weekend fade by the live rule on one stock perp's 5-minute candles of one weekend ({start ms: (o, h, l, c)},
    Friday's official close ref, monday = that Monday 09:00 New York): the first close 2.5% from ref that was also 2.5%
    away (same side) five minutes earlier, closing between Saturday 12:00 and Sunday 17:00; faded at that close, out at
    the take-profit half way back, the stop at three times the move (a candle touching both: the stop) or Monday 09:00;
    research costs. For the weekly market record and research/r3f."""
    ts = sorted(bars)
    lo, hi = (monday - timedelta(hours=45, minutes=5)).timestamp() * 1000, (monday - timedelta(hours=16)).timestamp() * 1000
    end, th, prev = (monday + timedelta(minutes=5)).timestamp() * 1000, WEEKEND["th"], None
    win = [t for t in ts if lo <= t < hi]
    if len(win) < 50 or abs(bars[win[0]][3] / ref - 1) > 0.2:
        return None  # thin data, or a perp that does not track this ticker's close
    for k, t in enumerate(ts):
        if not lo <= t < hi:
            continue
        dev = bars[t][3] / ref - 1
        if abs(dev) >= th and prev is not None and abs(prev) >= th and (dev > 0) == (prev > 0):
            e = bars[t][3]
            move, side = e - ref, -1 if dev > 0 else 1
            tp, sl = e - WEEKEND["tp"] * move, e + WEEKEND["stop"] * move
            out, why = None, "time"
            for t2 in ts[k + 1:]:
                if t2 >= end:
                    break
                _, h, l, c = bars[t2]
                if (h >= sl) if side < 0 else (l <= sl):
                    out, why = sl, "stop"
                    break
                if (l <= tp) if side < 0 else (h >= tp):
                    out, why = tp, "tp"
                    break
                out = c
            if out is None:
                return None
            return {"t0": t, "side": side, "dev": dev, "ret": side * (out / e - 1) - COST["weekend"], "why": why}
        prev = dev
    return None


def _hist_frame(bars: list) -> pd.DataFrame:
    d = pd.DataFrame(bars, columns=["t", "Open", "High", "Low", "Close", "Volume"])
    return d.set_index(pd.to_datetime(d.pop("t"), unit="ms")).sort_index()


def _atr_series(f: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = f.Close.shift(1)
    tr = pd.concat([f.High - f.Low, (f.High - pc).abs(), (f.Low - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def _vote(c: pd.Series) -> pd.Series:
    """engine.crypto_vote without numpy: the close against its 20/50/100-day averages, -1..+1."""
    return sum((d > 0).astype(int) - (d < 0).astype(int) for d in (c / c.rolling(n).mean() - 1 for n in (20, 50, 100))) / 3


def _summary(trades: list) -> dict:
    out = {}
    for k in {t["kind"] for t in trades}:
        rs = [t["ret"] for t in trades if t["kind"] == k and t.get("ret") is not None]
        if rs:
            out[k] = {"n": len(rs), "win": sum(r > 0 for r in rs) / len(rs), "avg": sum(rs) / len(rs)}
    return out


def crypto_history(bars: list, btc_bars: list, is_btc: bool = False) -> dict:
    """Past trend-long and dip signals on a coin's daily candles by the live rules: grades, BTC's regime, B dips bought
    by the 72-hour limit, the trend stop and the dips' insurance stop intraday, exits by the close rules, one trade at a
    time, fees and funding included. Research-style fills, not the user's: for the chart, how the signals did here."""
    f, b = _hist_frame(bars)[:-1], _hist_frame(btc_bars)[:-1]  # the forming bar is not a close yet
    if len(f) < 120 or len(b) < 200:
        return {"trades": [], "summary": {}}
    c, o, h, l = f.Close, f.Open.to_numpy(float), f.High.to_numpy(float), f.Low.to_numpy(float)
    a = _atr_series(f).to_numpy()
    v = _vote(c).to_numpy()
    bc = b.Close
    btc_up = (bc > bc.rolling(200).mean()).reindex(f.index).ffill().fillna(False).to_numpy()
    btc_vote = _vote(bc).reindex(f.index).ffill().fillna(0.0).to_numpy()
    btc_r2 = rsi(bc, 2).reindex(f.index).ffill().fillna(50.0).to_numpy()
    vr = (f.Volume / f.Volume.rolling(20).mean().shift(1)).to_numpy()
    dd90 = (c / c.rolling(90).max() - 1).to_numpy()
    sma200 = c.rolling(200).mean().to_numpy()
    r2 = rsi(c, 2).to_numpy()
    ma5 = c.rolling(5).mean().to_numpy()
    cl = c.to_numpy(float)
    dip = (cl > sma200) & (r2 < 5)
    trades, n, i = [], len(cl), 100
    while i < n:
        sig = None
        gn = int(vr[i] >= 1.0) + int(dd90[i] > -0.2) if vr[i] == vr[i] else 0
        if v[i] == 1 and v[i - 1] != 1 and btc_up[i] and gn >= 1 and not (gn == 1 and not is_btc and btc_vote[i] < 0):
            sig = ("trend", "A" if gn == 2 else "B")
        elif dip[i] and not dip[i - 1] and btc_up[i]:
            sc = int(vr[i] < 0.8) + int(cl[i] / sma200[i] - 1 > 0.3) + int(btc_r2[i] < 10)
            if sc >= 1:
                sig = ("cdip", "A" if sc >= 2 else "B")
        if not sig or not a[i] == a[i]:
            i += 1
            continue
        kind, g = sig
        t0 = int(f.index[i].value // 10 ** 6)
        k, px = i, cl[i]
        if kind == "cdip" and g == "B":  # bought only if the limit trades within 3 days, cancelled if the bounce comes first
            want = cl[i] - LIMIT_ATR * a[i]
            k = end = None
            for m in range(i + 1, min(n, i + 4)):
                if l[m] <= want:
                    k = m
                    break
                if cl[m] > ma5[m]:
                    end = m
                    break
            if k is None:  # unfilled; the market is free again at the bounce's close or when the order expires
                trades.append({"kind": kind, "grade": g, "t0": t0, "ts": t0, "p0": want, "filled": False,
                               **({"pending": True} if end is None and i + 3 >= n else {})})
                i = end if end is not None else i + 3
                continue
            px = min(o[k], want)
        stop = px - (STOP_ATR if kind == "trend" else INS_ATR) * a[i]
        j, out, why = None, None, None
        if k > i and cl[k] > ma5[k]:  # a limit filled on a bar that also closed above the 5-day: out at that close
            j, out, why = k, cl[k], "signal"
        for m in range(k + 1, n) if j is None else ():
            if o[m] <= stop or l[m] <= stop:
                j, out, why = m, min(o[m], stop), "stop"
                break
            if (kind == "trend" and v[m] < 1) or (kind == "cdip" and cl[m] > ma5[m]):
                j, out, why = m, cl[m], "signal"
                break
            if kind == "cdip" and m - i >= 10:
                j, out, why = m, cl[m], "time"
                break
        row = {"kind": kind, "grade": g, "t0": int(f.index[k].value // 10 ** 6), "ts": t0, "p0": px, "filled": True}
        if j is None:
            trades.append({**row, "open": True, "ret": None})
            break
        trades.append({**row, "t1": int(f.index[j].value // 10 ** 6), "p1": out, "why": why,
                       "ret": out / px - 1 - 2 * 0.0007 - 0.10 / 365 * (j - k)})
        i = j  # the live pass handles the exit first, then a new signal on the same close
    return {"trades": trades, "summary": _summary(trades)}


def us_history(f: pd.DataFrame, spy: pd.Series) -> dict:
    """Past graded RSI(2) dips (2-3 points, no news) on a US stock's daily bars (columns o h l c), by the live rules:
    bought at the signal close, out at the first close above the prior day's high (20 days at most) or the insurance stop."""
    f = f.dropna(subset=["c"])
    if len(f) < 260:
        return {"trades": [], "summary": {}}
    c, o, h, l = f.c, f.o.to_numpy(float), f.h.to_numpy(float), f.l.to_numpy(float)
    a = _atr_series(pd.DataFrame({"High": f.h, "Low": f.l, "Close": f.c}))
    s = spy.dropna().reindex(f.index).ffill()
    spy_up = (s > s.rolling(200).mean()).to_numpy()
    spy_r2 = rsi(s, 2).to_numpy()
    sma200 = c.rolling(200).mean()
    cond = ((c > sma200) & (rsi(c, 2) < 5)).to_numpy() & spy_up
    above = (c / sma200 - 1).to_numpy()
    r5a = ((c / c.shift(5) - 1) / (a / c)).to_numpy()
    news = ((c - c.shift(1)) / a.shift(1) < -2.5).to_numpy()
    av, cl = a.to_numpy(), c.to_numpy(float)
    trades, n, i = [], len(cl), 205
    while i < n:
        if not (cond[i] and not cond[i - 1]) or news[i] or rsi2_score(spy_r2[i], above[i], r5a[i]) < 2:
            i += 1
            continue
        px, stop = cl[i], cl[i] - INS_ATR * av[i]
        j, out, why = None, None, None
        for m in range(i + 1, min(n, i + 21)):
            if o[m] <= stop or l[m] <= stop:
                j, out, why = m, min(o[m], stop), "stop"
                break
            if cl[m] > h[m - 1] or m - i >= 20:
                j, out, why = m, cl[m], "signal" if cl[m] > h[m - 1] else "time"
                break
        row = {"kind": "rsi2", "grade": "A", "t0": int(f.index[i].value // 10 ** 6), "p0": px, "filled": True}
        if j is None:
            trades.append({**row, "open": True, "ret": None})
            break
        trades.append({**row, "t1": int(f.index[j].value // 10 ** 6), "p1": out, "why": why, "ret": out / px - 1 - 0.0016 - 0.10 / 365 * (j - i)})
        i = j + 1
    return {"trades": trades, "summary": _summary(trades)}
