"""What the live record may change by itself, written down before it runs (research/review_loop_design.md).

A signal kind is full, half or paused; a filter is off or promoted (its rejected signals open live at half risk). Both
follow from the closed trades alone, folded in time order, so plan routing (plans.route), the daily review's change log
and the research walk-forward (research/r42_learning_walkforward.py) run this one function. Nothing is stored: rolling
back is choosing an earlier RULES version, and version 0 is the rule the radar ran before (half risk while the live mean
is below what bad luck explains)."""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

from scipy.stats import t as student_t

WEIGHT = {"full": 1.0, "half": 0.5, "paused": 0.0}  # the risk a new plan of the kind gets
PAUSED = "paused"  # the shadow reason of a plan its paused kind would have opened
OWN = ("full", "busy", "stale")  # shadow reasons where the kind's own rule fired but no plan was placed (budget full, market
# busy, found too late): still that rule's results, so version 1 counts them in the kind's record
ZH = {"full": "正常", "half": "減半", "paused": "暫停", True: "放行（半倉）", False: "擋下"}


@dataclass(frozen=True)
class Rules:
    version: int
    note: str
    half_n: int = 10  # closed trades before the live record is judged at all
    half_z: float = 1.645  # one-sided 95%: a live mean below exp − z·sd/√n halves new plans
    pause_n: int | None = None  # None: never pause; else the fewest closed trades before a kind may be paused
    pause_months: int = 3  # and the fewest distinct close months
    pause_h: dict = field(default_factory=dict)  # per kind: the CUSUM bar, set by month-block simulation (research r42) so a
    # kind whose edge did not change crosses it in about 1% of two-year windows; a kind without a bar is never paused
    restore_n: int = 10  # paused trades followed in the shadow book before a paused kind may come back
    own_shadow: tuple = ()  # shadow reasons counted as the kind's own record (version 0 counted live plans only)
    promote_n: int | None = None  # None: never promote a filter
    promote_months: int = 6
    promote_alpha: float = 0.05 / 12  # one-sided, Bonferroni over the twelve filters


RULES = {
    0: Rules(0, "上線前的規則：實戰平均低於研究預期、超過運氣能解釋的範圍（單邊 95%）時，新計畫倉位減半"),
    1: Rules(1, "加上暫停與放行：暫停看「優勢消失」的累積證據（門檻依月份重抽模擬，誤判約 1%）；暫停後背景追蹤，回穩才恢復；"
                "濾網放行看按月分群檢定與多重檢定校正，只用半倉；預算滿、市場已有計畫或太晚發現的同類訊號也算進實戰紀錄",
             pause_n=20, promote_n=30, own_shadow=OWN,
             pause_h={"cdipA": 6.68, "cdipB": 10.33, "pead": 4.0, "rsi2": 9.13, "trendA": 9.44, "trendB": 2.32}),  # r42 calibrate-live
}
ACTIVE = 1


@dataclass(frozen=True)
class Trade:
    """One closed trade as the rules see it. reason None: live; PAUSED: what a paused kind would have traded; any other:
    the filter that turned it down (followed in the shadow book). promoted: a live trade opened because its filter was
    promoted. pct: notional over the account at entry, for the account check."""
    key: str
    ret: float
    closed: datetime
    reason: str | None = None
    promoted: str | None = None
    pct: float = 0.1


def cusum_step(c: float, x: float, mu: float, sd: float) -> float:
    """One trade's evidence that the edge is gone (mean 0) rather than intact (mean mu), as a normal log-likelihood
    ratio with the research sd, accumulated and floored at 0: losers push it up, a big winner pulls it back."""
    return max(0.0, c + mu / (sd * sd) * (mu / 2 - x)) if mu > 0 and sd > 0 else 0.0


def clustered_t(rets: list, closes: list, mu: float) -> tuple:
    """t of the mean of (ret − mu) with standard errors clustered by close month (CR1), and the number of months."""
    d = [r - mu for r in rets]
    n = len(d)
    if not n:
        return float("nan"), 0
    m = sum(d) / n
    g = defaultdict(float)
    for x, t in zip(d, closes):
        g[(t.year, t.month)] += x - m
    G = len(g)
    if G < 2:
        return float("nan"), G
    var = G / (G - 1) * sum(v * v for v in g.values()) / n ** 2
    return (m / math.sqrt(var) if var > 0 else math.copysign(math.inf, m) if m else 0.0), G


def crit(alpha: float, months: int) -> float:
    return float(student_t.ppf(1 - alpha, months - 1))


def _daily(trades: list, start: datetime, end: datetime, weight: float = 1.0) -> list:
    pnl = defaultdict(float)
    for x in trades:
        pnl[x.closed.date()] += weight * x.pct * x.ret
    days = max(1, (end.date() - start.date()).days + 1)
    return [pnl.get(start.date().fromordinal(start.date().toordinal() + i), 0.0) for i in range(days)]


def _sharpe(xs: list) -> float:
    n = len(xs)
    if n < 2:
        return 0.0
    m = sum(xs) / n
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))
    return m / sd * math.sqrt(365) if sd > 0 else 0.0


def account_gain(live: list, extra: list, weight: float = 0.5) -> tuple:
    """Daily P&L Sharpe of the live trades without and with `extra` at `weight`, from extra's first close to the last
    close of either: does adding the filter's signals improve the account, not only their own average?"""
    if not extra:
        return 0.0, 0.0
    start = min(x.closed for x in extra)
    end = max(x.closed for x in [*live, *extra])
    base = _daily([x for x in live if x.closed >= start], start, end)
    add = _daily(extra, start, end, weight)
    return _sharpe(base), _sharpe([a + b for a, b in zip(base, add)])


def _mean(xs: list) -> float:
    return sum(xs) / len(xs)


class Learner:
    """The fold, one closed trade at a time (the walk-forward asks for the state before every entry). expect: {key:
    (avg, sd)}; versus: {filter reason: the key whose expectation it is judged against}. Trades must arrive in close
    order."""

    def __init__(self, expect: dict, versus: dict, rules: Rules | None = None):
        self.rules, self.expect, self.versus = rules or RULES[ACTIVE], expect, versus
        self.kinds = {k: {"state": "full", "epoch": [], "since": [], "restored": False, "cusum": 0.0} for k in expect}
        self.filters = {x: {"on": False, "epoch": [], "live": []} for x, k in versus.items() if k in expect}
        self.live, self.events = [], []

    def _change(self, t, scope, name, old, new, rule, why, **kw):
        self.events.append({"t": t.isoformat(), "scope": scope, "name": name, "from": old, "to": new, "rule": rule, "why": why,
                            "version": self.rules.version, **kw})

    def add(self, tr: Trade):
        rules = self.rules
        if tr.reason is None:
            self.live.append(tr)
        if tr.key in self.kinds and tr.promoted is None and (tr.reason in (None, PAUSED) or tr.reason in rules.own_shadow):
            self._kind(tr, rules)
        x = tr.promoted or (tr.reason if tr.reason in self.filters else None)
        if x:
            self._filter(tr, x, rules)

    def _kind(self, tr: Trade, rules: Rules):
        ks, (mu, sd) = self.kinds[tr.key], self.expect[tr.key]
        if ks["state"] == "paused":
            ks["since"].append(tr)
            n = len(ks["since"])
            lo = mu - rules.half_z * sd / math.sqrt(n)
            if n >= rules.restore_n and _mean([x.ret for x in ks["since"]]) >= lo:
                avg = _mean([x.ret for x in ks["since"]])
                ks.update(state="half", epoch=[], since=[], restored=True)
                self._change(tr.closed, "kind", tr.key, "paused", "half", "restore",
                             f"暫停期間背景追蹤 {n} 筆平均 {avg:+.2%}，回到研究預期下緣 {lo:+.2%} 以上：恢復交易，先用半倉",
                             n=n, avg=avg, bound=lo)
            return
        ks["epoch"].append(tr)
        ks["cusum"] = cusum_step(ks["cusum"], tr.ret, mu, sd)
        rs = [x.ret for x in ks["epoch"]]
        n, avg = len(rs), _mean(rs)
        lo = mu - rules.half_z * sd / math.sqrt(n)
        new, rule, why, extra = ks["state"], None, "", {}
        h = rules.pause_h.get(tr.key)
        if rules.pause_n and h and n >= rules.pause_n and ks["cusum"] >= h:
            G = len({(x.closed.year, x.closed.month) for x in ks["epoch"]})
            if G >= rules.pause_months:
                new, rule = "paused", "pause"
                why = (f"實戰 {n} 筆、{G} 個月平均 {avg:+.2%}，研究預期 {mu:+.2%}；「優勢消失」的累積證據 {ks['cusum']:.1f} 超過門檻 {h:.1f}"
                       f"（訊號沒變時，兩年內誤判的機率約 1%）：暫停，新訊號只在背景追蹤")
                extra = {"cusum": ks["cusum"], "bar": h, "months": G}
        if rule is None:
            if n >= rules.half_n and avg < lo:
                new, rule = "half", "half"
                why = f"實戰 {n} 筆平均 {avg:+.2%}，低於研究預期 {mu:+.2%} 的運氣下緣 {lo:+.2%}：新計畫倉位減半"
            elif ks["restored"] and n < rules.half_n:
                new = "half"
            else:
                ks["restored"] = False
                new, rule = "full", "full"
                why = (f"實戰 {n} 筆平均 {avg:+.2%}，回到研究預期 {mu:+.2%} 的運氣下緣 {lo:+.2%} 以上：恢復正常倉位" if n >= rules.half_n
                       else f"恢復後實戰 {n} 筆，沒有低於研究預期：恢復正常倉位")
        if new != ks["state"]:
            old = ks["state"]
            ks["state"] = new
            if new == "paused":
                ks["since"], ks["cusum"] = [], 0.0
            self._change(tr.closed, "kind", tr.key, old, new, rule, why, n=n, avg=avg, exp=mu, bound=lo, **extra)

    def _filter(self, tr: Trade, x: str, rules: Rules):
        fs, (mu, sd) = self.filters[x], self.expect[self.versus[x]]
        fs["epoch"].append(tr)
        if fs["on"]:
            if tr.promoted:
                fs["live"].append(tr)
            n = len(fs["live"])
            if n >= rules.half_n:
                avg, lo = _mean([y.ret for y in fs["live"]]), mu - rules.half_z * sd / math.sqrt(n)
                if avg < lo:
                    fs.update(on=False, epoch=[], live=[])
                    self._change(tr.closed, "filter", x, True, False, "demote",
                                 f"放行後實戰 {n} 筆平均 {avg:+.2%}，低於「{self.versus[x]}」研究預期 {mu:+.2%} 的運氣下緣 {lo:+.2%}：重新擋下",
                                 n=n, avg=avg, exp=mu, bound=lo)
            return
        if not rules.promote_n or len(fs["epoch"]) < rules.promote_n:
            return
        rs, cs = [y.ret for y in fs["epoch"]], [y.closed for y in fs["epoch"]]
        tval, G = clustered_t(rs, cs, mu)
        if G < rules.promote_months or not tval >= crit(rules.promote_alpha, G):
            return
        h = len(rs) // 2  # both halves better, as the research gates ask; with month clustering it rarely binds, since a gap
        if not (_mean(rs[:h]) > mu and _mean(rs[h:]) > mu):  # between the halves already widens the standard error
            return
        s0, s1 = account_gain(self.live, fs["epoch"])
        if s1 < s0:
            return
        fs.update(on=True, live=[])
        avg = _mean(rs)
        self._change(tr.closed, "filter", x, False, True, "promote",
                     f"被這個濾網擋下的訊號 {len(rs)} 筆、{G} 個月平均 {avg:+.2%}，高於「{self.versus[x]}」研究預期 {mu:+.2%}；按月分群 t 值 "
                     f"{tval:.2f} ≥ {crit(rules.promote_alpha, G):.2f}，前後兩半都較好，加入後帳戶 Sharpe {s0:.2f} → {s1:.2f}：改為半倉放行",
                     n=len(rs), avg=avg, exp=mu, t_stat=tval, months=G, sharpe=[s0, s1])

    def snapshot(self) -> dict:
        return {"kinds": {k: v["state"] for k, v in self.kinds.items()}, "filters": {x: v["on"] for x, v in self.filters.items()},
                "events": list(self.events), "version": self.rules.version}


def fold(trades, expect: dict, versus: dict, rules: Rules | None = None) -> dict:
    """The states after every closed trade, in time order: {"kinds": {key: state}, "filters": {reason: promoted?},
    "events": [one dict per change, with its time, rule and reasons]}."""
    lr = Learner(expect, versus, rules)
    for tr in sorted(trades, key=lambda x: x.closed):
        lr.add(tr)
    return lr.snapshot()


def state_at(events: list, scope: str, name: str, t: datetime, default):
    """The state a kind or filter was in at time t (for the walk-forward: a trade gets the state at its entry)."""
    s = default
    for e in events:
        if e["scope"] == scope and e["name"] == name:
            if datetime.fromisoformat(e["t"]) > t:
                break
            s = e["to"]
    return s
