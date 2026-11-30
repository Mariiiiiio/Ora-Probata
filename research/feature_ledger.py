"""Feature ledger for the page reorganization: what the old front end could do (API calls, click actions, page loaders,
palette commands, server routes) and what it showed (headings, tab labels) against the new one. Every item that
disappears must have a reason; the script fails on any unexplained loss.

The visible layer exists because the code layer missed a loss: the watchlist table lived inside the 今日訊號 code, so
deleting that code "for the 今日訊號 page" silently took the table too (the user noticed, 2026-11-09). Visible items
from a section that was deleted whole inherit the section's reason; anything else needs its own line in UI_REASON.
Usage: python research/feature_ledger.py"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
OLD, NEW = ROOT / "research/review_out/backup-before", ROOT

REMOVED = {  # the user: 「用不到的就直接刪除」; each loss traced to the page that held it
    "/api/signals": "今日訊號 page: its chart-pattern signal cards went (their own research note says the setups barely predict); its watchlist table came back on 2026-11-09 as the 股票清單 page on /api/stocks",
    "/api/journal": "部位日誌 page: manual position journal, never used (0 positions saved in state.json)",
    "/api/plan": "部位日誌 sizing for a manual position",
    "/api/strategies": "策略回測 / 參數優化 page shells: the generic backtest catalog",
    "/api/backtest": "策略回測 page: generic single-ticker backtest, superseded by the research scripts and the radar's replays",
    "/api/optimize": "參數優化 page: in-sample parameter sweep",
    "/api/portfolio": "投組實驗室 page: mean-variance lab, unrelated to the strategies in use",
    "loadSignals": "今日訊號 page", "renderSignals": "今日訊號 page", "renderSigBody": "今日訊號 page", "sigCard": "今日訊號 page",
    "loadJournal": "部位日誌 page", "renderJournal": "部位日誌 page", "openTable": "部位日誌 page", "closedTable": "部位日誌 page",
    "journalAction": "部位日誌 page", "notifyAlerts": "部位日誌 toasts", "openPos": "部位日誌 new-position dialog",
    "editPos": "部位日誌 dialog", "closePos": "部位日誌 dialog", "afterJournalChange": "部位日誌 dialog", "dlgShell": "部位日誌 dialog",
    "dlgError": "部位日誌 dialog", "openBacktest": "策略回測 page", "runBacktest": "策略回測 page", "runOptimize": "參數優化 page",
    "runPortfolio": "投組實驗室 page", "cmpTable": "metric table of the three backtest pages", "paramFields": "策略回測 form", "readParams": "策略回測 form", "pooledTxt": "今日訊號 card",
    "data-newpos": "部位日誌 new-position button", "data-bt": "策略回測 button", "data-act=raise": "部位日誌 raise stop",
    "data-act=edit": "部位日誌 edit", "data-act=close": "部位日誌 close", "data-act=del": "部位日誌 delete",
    "palette:建立部位": "部位日誌", "palette:回測": "策略回測",
}


def js_items(src: str) -> dict:
    items = {}
    for m in re.finditer(r'api\(\s*[`"](/api/[a-z\-/]+)', src):
        items[m.group(1).rstrip("/")] = "api"
    for m in re.finditer(r'^(?:async\s+)?function\s+(\w+)', src, re.M):
        items[m.group(1)] = "function"
    for m in re.finditer(r'data-(newpos|bt|go|open|chart|report|file|retry|day|sim)\b', src):
        items["data-" + m.group(1)] = "click"
    for m in re.finditer(r'data-act="([a-z\-]+)"', src):
        items["data-act=" + m.group(1)] = "click"
    for m in re.finditer(r'label: `(建立部位|回測|分析|加入或移出觀察清單)', src):
        items["palette:" + m.group(1)] = "palette"
    if "為 ${Q} 建立部位" in src:
        items["palette:建立部位"] = "palette"
    if "回測 ${Q}" in src:
        items["palette:回測"] = "palette"
    return items


def routes(src: str) -> set:
    return {m.group(1) for m in re.finditer(r'@app\.(?:get|post|put|patch|delete)\("([^"]+)"', src)}


SECTION_REASON = {  # sections deleted whole (by their marker in the old app.js, or their page id in the old index.html)
    "journal": "部位日誌 page, never used", "position dialog": "部位日誌 dialog",
    "backtest / optimize / portfolio": "the three backtest pages", "v-backtest": "策略回測 page", "v-optimize": "參數優化 page",
    "v-portfolio": "投組實驗室 page",
}
UI_REASON = {
    "tab:觀察清單總表": "moved: the 股票清單 page",
    "heading:今日訊號": "the page title; its signal cards went, its watchlist table is the 股票清單 page",
    "heading:最佳交易設定": "a today-page box listing the 今日訊號 cards, which went",
    "heading:持倉警示": "a today-page box for 部位日誌 positions, which went",
    "heading:近期財報（觀察清單）": "moved: the 股票清單 page's 下次財報 column (the today page lists the Pionex-tradable ones)",
    "heading:市場總覽": "renamed 今日總覽",
    "heading:模擬交易": "renamed 趨勢動能前五, matching its card",
}


def ui_items(js: str, html: str) -> dict:
    """Visible headings and tab labels -> the section of the old code that drew them."""
    marks = [(m.start(), m.group(1).strip()) for m in re.finditer(r"/\* =+ ([^*]+)\*/", js)]
    pages = [(m.start(), m.group(1)) for m in re.finditer(r'id="(v-\w+)"', html)]
    at = lambda pos, tbl: max([n for p, n in tbl if p <= pos] or ["top"], key=lambda n: max(p for p, m in tbl if m == n and p <= pos))  # noqa: E731
    out = {}
    for src, tbl in ((js, marks), (html, pages)):
        for pat, kind in ((r"<h[123][^>]*>(?:<i [^>]*></i>)?([^<$`{]+)", "heading"), (r'data-v="[^"]*"(?: [^>]*)?>(?:<i [^>]*></i>)?([^<$`{]+)</button>', "tab")):
            for m in re.finditer(pat, src):
                if m.group(1).strip():
                    out.setdefault(f"{kind}:{m.group(1).strip()}", at(m.start(), tbl))
    return out


old_js, new_js = js_items((OLD / "web/app.js").read_text("utf-8")), js_items((NEW / "web/app.js").read_text("utf-8"))
old_rt, new_rt = routes((OLD / "app.py").read_text("utf-8")), routes((NEW / "app.py").read_text("utf-8"))
lost = sorted(set(old_js) - set(new_js))
lost_routes = sorted(r for r in old_rt - new_rt)
unexplained = [x for x in lost if x not in REMOVED] + [r for r in lost_routes if not any(r.startswith(k) for k in REMOVED if k.startswith("/api"))]
print(f"front end: {len(old_js)} items before, {len(new_js)} after; gone {len(lost)}, new {len(set(new_js) - set(old_js))}")
print(f"server routes: {len(old_rt)} before, {len(new_rt)} after; gone {lost_routes}; new {sorted(new_rt - old_rt)}")
for x in lost:
    print(f"  gone  {x:<28} {REMOVED.get(x, '!! UNEXPLAINED')}")
for x in sorted(set(new_js) - set(old_js)):
    print(f"  new   {x}")
old_ui = ui_items((OLD / "web/app.js").read_text("utf-8"), (OLD / "web/index.html").read_text("utf-8"))
new_ui = ui_items((NEW / "web/app.js").read_text("utf-8"), (NEW / "web/index.html").read_text("utf-8"))
print(f"visible: {len(old_ui)} headings and tabs before, {len(new_ui)} after")
for x in sorted(set(old_ui) - set(new_ui)):
    why = UI_REASON.get(x) or SECTION_REASON.get(old_ui[x])
    print(f"  gone  {x:<36} [{old_ui[x]}] {why or '!! UNEXPLAINED'}")
    if not why:
        unexplained.append(x)
print("NO UNEXPLAINED LOSS" if not unexplained else f"UNEXPLAINED: {unexplained}")
sys.exit(1 if unexplained else 0)
