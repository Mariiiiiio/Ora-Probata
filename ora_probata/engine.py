"""Quant engine: indicators, trade setups, event studies, market regime and plain-language reads.
Pure functions over pandas data. gs-quant does the time-series math; nothing here touches the network."""
import math

import numpy as np
import pandas as pd

import gs_quant.timeseries as ts
from gs_quant.timeseries import Window
from gs_quant.timeseries.statistics import LinearRegression

DAYS = 252

# ---------------------------------------------------------------- universe & names
NAMES = {
    "SPY": "S&P 500", "QQQ": "那斯達克 100", "DIA": "道瓊工業", "IWM": "羅素 2000", "^SOX": "費城半導體",
    "^VIX": "VIX 恐慌指數", "^VIX9D": "VIX 9 日", "^VIX3M": "VIX 3 個月", "^TWII": "台灣加權指數",
    "006201.TWO": "富櫃 50", "TWD=X": "美元/台幣", "0050.TW": "元大台灣 50", "^N225": "日經 225",
    "^KS11": "韓國綜合", "^HSI": "恆生指數", "^GDAXI": "德國 DAX", "^TNX": "美債 10 年", "^IRX": "美債 3 個月",
    "DX-Y.NYB": "美元指數", "JPY=X": "美元/日圓", "GC=F": "黃金", "CL=F": "原油", "HG=F": "銅",
    "BTC-USD": "比特幣", "ETH-USD": "以太幣", "HYG": "高收益債", "LQD": "投資級債", "TLT": "20 年美債",
    "GLD": "黃金 ETF", "SLV": "白銀 ETF", "USO": "原油 ETF", "SMH": "半導體 ETF", "AAPL": "蘋果", "MSFT": "微軟", "NVDA": "輝達", "AMZN": "亞馬遜",
    "GOOGL": "Alphabet", "META": "Meta", "TSLA": "特斯拉", "AVGO": "博通", "AMD": "超微", "TSM": "台積電 ADR",
    "NFLX": "Netflix", "JPM": "摩根大通", "XOM": "埃克森美孚", "LLY": "禮來", "COST": "好市多",
    "ORCL": "甲骨文", "CRM": "Salesforce", "PLTR": "Palantir", "MU": "美光", "QCOM": "高通", "GS": "高盛",
    "V": "Visa", "MA": "萬事達卡", "UNH": "聯合健康", "ABBV": "艾伯維", "CVX": "雪佛龍", "WMT": "沃爾瑪",
    "HD": "家得寶", "CAT": "開拓重工", "GE": "GE 航太", "BA": "波音", "DIS": "迪士尼", "UBER": "Uber",
    "ES=F": "標普期貨", "NQ=F": "那指期貨", "YM=F": "道瓊期貨", "RTY=F": "羅素期貨", "^FVX": "美債 5 年",
    "2330.TW": "台積電", "2317.TW": "鴻海", "2454.TW": "聯發科", "2308.TW": "台達電", "2382.TW": "廣達",
    "2412.TW": "中華電", "2881.TW": "富邦金", "2882.TW": "國泰金", "2891.TW": "中信金", "2303.TW": "聯電",
    "3711.TW": "日月光投控", "2603.TW": "長榮", "1301.TW": "台塑", "2002.TW": "中鋼", "3008.TW": "大立光",
    "2357.TW": "華碩", "6669.TW": "緯穎", "3231.TW": "緯創", "XLK": "科技", "XLC": "通訊服務",
    "XLY": "非必需消費", "XLF": "金融", "XLV": "醫療保健", "XLI": "工業", "XLE": "能源", "XLB": "原物料",
    "XLP": "必需消費", "XLU": "公用事業", "XLRE": "不動產",
}
SECTORS = [(t, NAMES[t]) for t in ("XLK", "XLC", "XLY", "XLF", "XLV", "XLI", "XLE", "XLB", "XLP", "XLU", "XLRE")]
MEGA = [(t, NAMES[t]) for t in ("AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "NFLX", "ORCL",
                                "JPM", "LLY")]
BOARD = [
    ("美股指數", ["SPY", "QQQ", "DIA", "IWM", "^SOX", "^VIX"]),
    ("指數期貨", ["ES=F", "NQ=F", "YM=F", "RTY=F"]),
    ("利率與美元", ["^TNX", "^IRX", "DX-Y.NYB", "TWD=X"]),
    ("商品與加密", ["GC=F", "CL=F", "HG=F", "BTC-USD"]),
    ("國際", ["^N225", "^TWII", "^HSI", "^GDAXI"]),
]
MARKET_TICKERS = sorted({t for _, g in BOARD for t in g} | {t for t, _ in SECTORS} | {t for t, _ in MEGA}
                        | {"^VIX9D", "^VIX3M", "HYG", "LQD"})
DEFAULT_WATCH = ["SPY", "QQQ", "IWM", "SMH", "TLT", "GLD", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA",
                 "AVGO", "AMD", "TSM", "NFLX", "ORCL", "CRM", "PLTR", "MU", "QCOM", "JPM", "GS", "V", "MA", "LLY",
                 "UNH", "ABBV", "XOM", "CVX", "COST", "WMT", "HD", "CAT", "GE", "BA", "DIS", "UBER", "BTC-USD"]
YIELDS = {"^TNX", "^IRX"}


# ---------------------------------------------------------------- small helpers
def rl(s, nd=4):
    """Array-like -> JSON list, non-finite -> null."""
    return [round(float(v), nd) if np.isfinite(v) else None for v in np.asarray(s, dtype=float)]


def dl(idx):
    return [d.strftime("%Y-%m-%d") for d in idx]


def num(x, nd=4):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def clip(x, lo=-1.0, hi=1.0):
    return x.clip(lo, hi) if isinstance(x, pd.Series) else float(min(hi, max(lo, x)))


def sgn(x):
    return 0.0 if not np.isfinite(x) else float(np.sign(x))


def sma(s, n):
    return ts.moving_average(s, n).reindex(s.index)  # first n bars stay NaN, no half-warm averages


def vs_ma(s, n=50):
    return s / sma(s, n) - 1


def ret(s, n):
    s = s.dropna()
    return float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None


# ---------------------------------------------------------------- indicator frame
def frame(df: pd.DataFrame) -> pd.DataFrame:
    """OHLCV -> one frame with every indicator the setups, charts and reads need (gs-quant math)."""
    c, h, l, v = df.Close, df.High.fillna(df.Close), df.Low.fillna(df.Close), df.Volume.fillna(0)
    F = pd.DataFrame({"o": df.Open.fillna(c), "h": h, "l": l, "c": c, "v": v})
    F["sma20"], F["sma50"], F["sma200"] = sma(c, 20), sma(c, 50), sma(c, 200)
    F["rsi14"] = ts.relative_strength_index(c, 14).reindex(c.index)
    F["rsi2"] = ts.relative_strength_index(c, 2).reindex(c.index)
    bb = ts.bollinger_bands(c, 20, 2).reindex(c.index)
    F["bb_lo"], F["bb_hi"] = bb.iloc[:, 0], bb.iloc[:, 1]
    F["bbw"] = (F.bb_hi - F.bb_lo) / F.sma20
    F["macd"] = ts.macd(c, 12, 26, 1).reindex(c.index)
    F["macd_sig"] = ts.macd(c, 12, 26, 9).reindex(c.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    F["atr"] = ts.smoothed_moving_average(tr, 14).reindex(c.index)  # Wilder ATR
    F["vol20"] = ts.volatility(c, 20).reindex(c.index) / 100
    F["hi55"], F["lo55"] = c.rolling(55).max().shift(1), c.rolling(55).min().shift(1)
    F["hi252"] = h.rolling(252, min_periods=120).max()
    F["lo252"] = l.rolling(252, min_periods=120).min()
    avg_v = v.rolling(20).mean().shift(1)
    F["vr"] = (v / avg_v).where(avg_v > 0)
    for n in (21, 63, 126, 189, 252):
        F[f"r{n}"] = c / c.shift(n) - 1
    return F


def trend_state(x) -> str:
    if not np.isfinite(x.sma200):
        return "unknown"
    up_px, up_ma = x.c > x.sma200, x.sma50 > x.sma200
    return "up" if up_px and up_ma else "down" if not up_px and not up_ma else "recovering" if up_px else "weakening"


TREND_NAME = {"up": "多頭", "down": "空頭", "recovering": "築底", "weakening": "轉弱", "unknown": "資料不足"}


def tech_score(F) -> dict:
    """Composite -100..100 from six indicators. A description of the chart, not a forecast."""
    x, hist = F.iloc[-1], F.macd - F.macd_sig
    sd = (x.bb_hi - x.bb_lo) / 4
    z = (x.c - (x.bb_hi + x.bb_lo) / 2) / sd if sd else 0.0
    mom = F.c.iloc[-22] / F.c.iloc[-min(len(F), 253)] - 1
    comps = [
        ("趨勢", "價格 vs 200 日均線", sgn(x.c - x.sma200), f"{x.c / x.sma200 - 1:+.1%}" if np.isfinite(x.sma200) else "n/a"),
        ("均線結構", "50 vs 200 日均線", sgn(x.sma50 - x.sma200), "多頭排列" if x.sma50 > x.sma200 else "空頭排列"),
        ("動能", "12-1 月報酬", clip(mom / 0.2), f"{mom:+.1%}"),
        ("MACD", "柱狀體方向", sgn(hist.iloc[-1]), f"{hist.iloc[-1]:+.2f}"),
        ("RSI", "14 日相對強弱", clip((50 - x.rsi14) / 20) if (x.rsi14 < 30 or x.rsi14 > 70) else 0.0, f"{x.rsi14:.0f}"),
        ("布林位置", "均值回歸 z", clip(-z / 2), f"{z:+.1f}σ"),
    ]
    w = [0.25, 0.15, 0.2, 0.15, 0.125, 0.125]
    score = round(sum(c[2] * wi for c, wi in zip(comps, w)) * 100)
    label = ("強烈偏多" if score >= 50 else "偏多" if score >= 15 else "強烈偏空" if score <= -50
             else "偏空" if score <= -15 else "中性")
    return {"score": score, "label": label,
            "components": [{"name": a, "desc": b, "value": round(c, 2), "reading": d} for a, b, c, d in comps]}


# ---------------------------------------------------------------- trade setups
def _uptrend(F):
    return (F.c > F.sma200) & (F.sma50 > F.sma200)


def _cross_up(a, b):
    return (a > b) & (a.shift(1) <= b.shift(1))


def _cross_dn(a, b):
    return (a < b) & (a.shift(1) >= b.shift(1))


# side: long = entry idea, watch = wait for a trigger, risk = warning for holders.
# h = holding horizon for the event study, fresh = bars a trigger stays "active".
SETUPS = {
    "pullback": dict(name="趨勢回檔", side="long", h=10, fresh=1,
                     why="多頭排列中回檔到 20 與 50 日均線之間，RSI 降溫",
                     exit="停損出場，或收盤跌破 50 日均線出場",
                     cond=lambda F: _uptrend(F) & (F.c <= F.sma20) & (F.c >= F.sma50 - 0.5 * F.atr) & (F.rsi14 < 50)),
    "breakout": dict(name="突破新高", side="long", h=20, fresh=3,
                     why="收盤突破前 55 日最高價且成交量放大",
                     exit="收盤跌破 20 日低點出場，讓獲利奔跑",
                     cond=lambda F: (F.c > F.hi55) & (F.vr.isna() | (F.vr >= 1.3))),
    "rsi2": dict(name="短線超賣", side="long", h=5, fresh=1,
                 why="長線多頭中 RSI(2) 跌破 5，短線賣壓過度（大盤也超賣、高於 200 日線 6% 以上、5 日跌幅達 2.5 倍 ATR 三項中符合兩項以上才有優勢）",
                 exit="收盤站上 5 日均線即出場，通常 3 天內；不設近停損（研究顯示 2 倍 ATR 內的停損會吃掉優勢），停損欄是災難線",
                 cond=lambda F: (F.c > F.sma200) & (F.rsi2 < 5)),  # < 5 beat < 10 in both halves (research/r5_rsi2.py)
    "golden": dict(name="黃金交叉", side="long", h=60, fresh=5,
                   why="50 日均線向上穿越 200 日均線，中長線轉多",
                   exit="50 日均線跌回 200 日均線下方出場",
                   cond=lambda F: _cross_up(F.sma50, F.sma200)),
    "leader": dict(name="強勢領先", side="long", h=20, fresh=1,
                   why="距 52 週高點 3% 內、半年漲幅逾 15%、均線多頭排列",
                   exit="收盤跌破 50 日均線出場",
                   cond=lambda F: (F.c >= 0.97 * F.hi252) & _uptrend(F) & (F.r126 > 0.15)),
    "squeeze": dict(name="波動壓縮", side="watch", h=10, fresh=1,
                    why="布林帶寬收斂到半年低點，大行情醞釀中",
                    exit="突破布林上軌再進場；跌破下軌代表選擇向下",
                    cond=lambda F: F.bbw <= F.bbw.rolling(126).min() * 1.05),
    "breakdown": dict(name="跌破支撐", side="risk", h=20, fresh=3,
                      why="收盤跌破前 55 日最低價", exit="持有者應執行停損或減碼",
                      cond=lambda F: F.c < F.lo55),
    "lost200": dict(name="跌破年線", side="risk", h=20, fresh=3,
                    why="收盤跌破 200 日均線", exit="長線趨勢轉弱，等待站回再評估",
                    cond=lambda F: _cross_dn(F.c, F.sma200)),
    "death": dict(name="死亡交叉", side="risk", h=60, fresh=5,
                  why="50 日均線向下穿越 200 日均線", exit="中長線轉空，避免逢低承接",
                  cond=lambda F: _cross_dn(F.sma50, F.sma200)),
    "overheat": dict(name="短線過熱", side="risk", h=10, fresh=1,
                     why="RSI(14) 高於 75 且收在布林上軌之外", exit="不宜追高，可分批獲利了結",
                     cond=lambda F: (F.rsi14 > 75) & (F.c > F.bb_hi)),
}


def triggers(cond: pd.Series) -> np.ndarray:
    """Indices of the first bar of each run where cond is true."""
    a = cond.to_numpy(dtype=bool)
    return np.flatnonzero(a & ~np.r_[False, a[:-1]])


def event_study(F, cond: pd.Series, h: int, side: str) -> dict:
    """What happened h bars after past triggers vs. any random h-bar window on the same ticker.
    Non-overlapping events only; entry at the trigger-day close."""
    c = F.c.to_numpy(dtype=float)
    kept, last = [], -h
    for i in triggers(cond):
        if i - last >= h:
            kept.append(int(i))
            last = i
    fwd = np.full(len(c), np.nan)
    if len(c) > h:
        fwd[:-h] = c[h:] / c[:-h] - 1
    ev = np.array([fwd[i] for i in kept if np.isfinite(fwd[i])])
    base = fwd[np.isfinite(fwd)]
    if side == "watch":  # squeeze is about size of the move, not direction
        ev, base = np.abs(ev), np.abs(base)
    out = {"n": int(len(ev)), "h": h, "idx": kept,
           "base_avg": num(base.mean()) if len(base) else None, "base_win": num((base > 0).mean()) if len(base) else None}
    if len(ev):
        se = ev.std(ddof=1) / math.sqrt(len(ev)) if len(ev) > 1 else float("nan")
        out.update(avg=num(ev.mean()), med=num(np.median(ev)), win=num((ev > 0).mean()),
                   best=num(ev.max()), worst=num(ev.min()),
                   t=num((ev.mean() - base.mean()) / se, 2) if se and np.isfinite(se) and se > 0 else 0.0)
    return out


def setup_status(F, cfg, cond=None):
    cond = cfg["cond"](F) if cond is None else cond
    trig = triggers(cond)
    active = bool(cond.iloc[-cfg["fresh"]:].any())
    days = int(len(F) - 1 - trig[-1]) if len(trig) else None
    return active, days, cond


def rs_ratings(frames: dict) -> dict:
    """IBD-style relative strength: weighted 3/6/9/12-month return ranked 1-99 across the universe."""
    raw = {t: 0.4 * F.r63.iloc[-1] + 0.2 * F.r126.iloc[-1] + 0.2 * F.r189.iloc[-1] + 0.2 * F.r252.iloc[-1]
           for t, F in frames.items()}
    s = pd.Series(raw, dtype=float).dropna()
    return {t: int(round(1 + 98 * v)) for t, v in s.rank(pct=True).items()} if len(s) > 1 else {}


def watch_row(t, F, rs) -> dict:
    x, c = F.iloc[-1], F.c
    tech = tech_score(F)
    return {"t": t, "name": NAMES.get(t, ""), "last": num(x.c, 2), "chg": num(c.iloc[-1] / c.iloc[-2] - 1),
            "r1m": num(x.r21), "r3m": num(x.r63), "r1y": num(x.r252), "vol": num(x.vol20), "rsi": num(x.rsi14, 1),
            "dd": num(x.c / x.hi252 - 1), "score": tech["score"], "label": tech["label"], "rs": rs,
            "trend": TREND_NAME[trend_state(x)], "spark": rl(c.iloc[-66:], 2), "date": c.index[-1].strftime("%Y-%m-%d")}


# ---------------------------------------------------------------- single-ticker reads
def key_levels(F, lookback=250, k=5) -> list:
    """Swing pivots + moving averages + 52-week extremes, merged when closer than half an ATR."""
    x = F.iloc[-1]
    atr = x.atr if np.isfinite(x.atr) and x.atr > 0 else x.c * 0.02
    G = F.iloc[-lookback:]
    hi = G.h[G.h == G.h.rolling(2 * k + 1, center=True).max()]
    lo = G.l[G.l == G.l.rolling(2 * k + 1, center=True).min()]
    cand = [(v, "前高", d) for d, v in hi.items()] + [(v, "前低", d) for d, v in lo.items()]
    cand += [(x.sma20, "20 日均線", None), (x.sma50, "50 日均線", None), (x.sma200, "200 日均線", None),
             (x.hi252, "52 週高點", None), (x.lo252, "52 週低點", None)]
    cand = sorted((float(v), lab, d) for v, lab, d in cand if np.isfinite(v))
    merged = []
    for v, lab, d in cand:
        if merged and v - merged[-1]["price"] < 0.5 * atr:
            m = merged[-1]
            m["touch"] += 1
            if lab not in m["labels"]:
                m["labels"].append(lab)
            continue
        merged.append({"price": v, "labels": [lab], "touch": 1, "date": d.strftime("%Y-%m-%d") if d is not None else None})
    for m in merged:
        m["label"] = "、".join(m.pop("labels"))
        m["dist"] = num(m["price"] / x.c - 1)
        m["price"] = num(m["price"], 2)
        m["kind"] = "res" if m["price"] > x.c else "sup"
    above = [m for m in merged if m["kind"] == "res"][:4]
    below = [m for m in merged if m["kind"] == "sup"][-4:]
    return above[::-1] + below[::-1]  # high -> low, nearest levels around the price


def expected_move(F) -> dict:
    x = F.iloc[-1]
    vol = F.vol20.dropna()
    pct = ts.percentiles(vol, w=Window(252, 0)).iloc[-1] / 100 if len(vol) > 30 else None
    sd = x.vol20 / math.sqrt(DAYS)
    return {"vol": num(x.vol20), "pct": num(pct), "ranges": [
        {"label": lab, "pct": num(sd * math.sqrt(n)), "lo": num(x.c * (1 - sd * math.sqrt(n)), 2),
         "hi": num(x.c * (1 + sd * math.sqrt(n)), 2)} for lab, n in (("明日", 1), ("一週", 5), ("一個月", 21))]}


def trend_quality(c: pd.Series, n=90) -> dict:
    """Clenow-style: annualised slope of log price x R^2 of the fit (gs-quant regression)."""
    y = np.log(c.iloc[-n:])
    X = pd.Series(np.arange(len(y), dtype=float), index=y.index)
    lr = LinearRegression(X, y)
    ann, r2 = math.exp(lr.coefficient(1) * DAYS) - 1, float(lr.r_squared())
    return {"ann": num(ann), "r2": num(r2), "score": num(ann * r2)}


def seasonality(c: pd.Series, years=10) -> dict:
    m = c.resample("ME").last().pct_change().dropna()
    m = m[m.index.year > m.index[-1].year - years]
    mat = (pd.DataFrame({"y": m.index.year, "m": m.index.month, "r": m.values})
           .pivot(index="y", columns="m", values="r").reindex(columns=range(1, 13)))
    return {"years": [int(y) for y in mat.index], "matrix": [rl(row) for row in mat.values],
            "avg": rl(mat.mean()), "win": rl((mat > 0).sum() / mat.notna().sum().replace(0, np.nan)),
            "month": int(c.index[-1].month)}


def metrics(eq: pd.Series, rf=0.0) -> dict:
    eq = eq.dropna()
    r = ts.returns(eq).iloc[1:]
    n = len(r)
    if n < 2 or eq.iloc[0] <= 0:
        return {}
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (DAYS / n) - 1
    vol = float(ts.volatility(eq, Window(n, 0)).iloc[-1]) / 100
    down = r[r < 0].std() * math.sqrt(DAYS)
    mdd = float(ts.max_drawdown(eq, Window(n + 1, 0)).min())
    out = {"total": eq.iloc[-1] / eq.iloc[0] - 1, "cagr": cagr, "vol": vol,
           "sharpe": (r.mean() * DAYS - rf) / vol if vol else 0, "sortino": (r.mean() * DAYS - rf) / down if down else 0,
           "mdd": mdd, "calmar": cagr / abs(mdd) if mdd else 0, "var95": -float(np.percentile(r, 5)),
           "skew": float(r.skew()), "kurt": float(r.kurt())}
    return {k: num(v) for k, v in out.items()}


def story(F, levels, active, reg, rel3m, bench_name, events, ex, tq) -> dict:
    """Plain-language read of the chart, ending in an if-then plan a trader can act on."""
    x = F.iloc[-1]
    st = trend_state(x)
    atr = x.atr if np.isfinite(x.atr) else x.c * 0.02
    P = []
    if st == "up":
        t = f"多頭排列。價格在 200 日均線上方 {x.c / x.sma200 - 1:.1%}，50 日均線位於 200 日均線之上。"
    elif st == "down":
        t = f"空頭排列。價格在 200 日均線下方 {1 - x.c / x.sma200:.1%}，50 日均線位於 200 日均線之下。"
    elif st == "recovering":
        t = f"築底轉強。價格已站上 200 日均線（{x.c / x.sma200 - 1:+.1%}），但 50 日均線仍在其下，尚待黃金交叉確認。"
    elif st == "weakening":
        t = f"多頭轉弱。價格跌破 200 日均線（{x.c / x.sma200 - 1:+.1%}），50 日均線仍在其上，需要盡快收復。"
    else:
        t = "上市不足 200 個交易日，無法判斷長期趨勢。"
    if tq and tq.get("r2") is not None:
        q = "平穩" if tq["r2"] > 0.7 else "震盪" if tq["r2"] < 0.3 else "普通"
        t += f"近 90 日走勢{q}（R² {tq['r2']:.2f}，年化斜率 {tq['ann']:+.0%}）。"
    P.append({"title": "趨勢", "text": t})

    hist = F.macd - F.macd_sig
    h0, h1, prev = hist.iloc[-1], hist.iloc[-2], hist.iloc[-4:-1]
    if h0 > 0 and (prev <= 0).any():
        mt = "剛翻正，短線動能轉強"
    elif h0 < 0 and (prev >= 0).any():
        mt = "剛翻負，短線動能轉弱"
    else:
        mt = ("為正且" if h0 > 0 else "為負且") + ("擴大" if abs(h0) > abs(h1) else "收斂")
    rsi = x.rsi14
    rt = "超買" if rsi >= 70 else "偏強" if rsi >= 60 else "中性" if rsi > 40 else "偏弱" if rsi > 30 else "超賣"
    P.append({"title": "動能", "text": f"RSI(14) {rsi:.0f}，{rt}；MACD 柱體{mt}。近 1 個月 {x.r21:+.1%}，近 3 個月 {x.r63:+.1%}。"})

    wk = ex["ranges"][1]
    vp = ex.get("pct")
    vt = "" if vp is None else f"，位於過去一年第 {vp * 100:.0f} 百分位（{'低波動' if vp < 0.2 else '高波動' if vp > 0.8 else '正常'}）"
    P.append({"title": "波動", "text": f"20 日年化波動 {x.vol20:.0%}{vt}。以目前波動估算，一週內約 68% 機率落在 {wk['lo']:,.2f} 至 {wk['hi']:,.2f}（±{wk['pct']:.1%}）。"})

    res = next((m for m in reversed(levels) if m["kind"] == "res"), None)
    sup = next((m for m in levels if m["kind"] == "sup"), None)
    pt = f"距 52 週高點 {x.c / x.hi252 - 1:.1%}。" if np.isfinite(x.hi252) else ""
    pt += (f"最近壓力 {res['price']:,.2f}（{res['label']}，{res['dist']:+.1%}）" if res else "位於近一年新高，上方沒有歷史壓力")
    pt += f"；最近支撐 {sup['price']:,.2f}（{sup['label']}，{sup['dist']:+.1%}）。" if sup else "。"
    P.append({"title": "位置", "text": pt})

    if rel3m is not None:
        P.append({"title": "相對強度", "text": f"近 3 個月相對 {bench_name} {rel3m:+.1%}，{'強於' if rel3m > 0 else '弱於'}大盤。"})

    if active:
        P.append({"title": "訊號", "text": "觸發中：" + "、".join(
            f"{a['name']}（{a['edge_text']}）" for a in active) + "。"})
    else:
        P.append({"title": "訊號", "text": "目前沒有觸發中的交易設定，耐心等待比勉強進場更重要。"})

    ev = []
    if events.get("earnings_days") is not None and 0 <= events["earnings_days"] <= 45:
        ev.append(f"財報預計 {events['earnings']}（{events['earnings_days']} 天後），持有過財報需承擔跳空風險")
    if events.get("exdiv_days") is not None and 0 <= events["exdiv_days"] <= 30:
        ev.append(f"除息日 {events['exdiv']}（{events['exdiv_days']} 天後）")
    if ev:
        P.append({"title": "事件", "text": "；".join(ev) + "。"})

    s20, s50, s200 = x.sma20, x.sma50, x.sma200
    if st == "up":
        if rsi >= 70 or x.c > x.bb_hi:
            plan = f"多頭但短線過熱，不宜追高。等回測 20 日均線 {s20:,.2f} 附近或整理後再找進場點。"
        elif x.c < s50:
            plan = (f"多頭格局中的深回檔，已跌破 50 日均線 {s50:,.2f}。關鍵在 200 日均線 {s200:,.2f} 能否守住；"
                    f"重新站回 50 日均線前不宜加碼，收盤跌破 {s200 - 0.5 * atr:,.2f} 則趨勢轉弱。")
        elif x.c <= s20:
            plan = f"多頭格局中的回檔。守住 50 日均線 {s50:,.2f} 一帶可視為布局區，收盤跌破 {s50 - 0.5 * atr:,.2f} 則短線轉弱。"
        elif np.isfinite(x.hi252) and x.c >= 0.97 * x.hi252:
            plan = f"強勢股位於高檔。站穩 {x.hi252:,.2f} 有機會續創新高，停損可放在 {x.c - 2 * atr:,.2f}（2 倍 ATR）。"
        else:
            plan = f"多頭延續。沿 20 日均線 {s20:,.2f} 操作，收盤跌破 50 日均線 {s50:,.2f} 再減碼。"
    elif st == "down":
        plan = (f"空頭中的超賣。反彈多半止於 20 日均線 {s20:,.2f} 或 50 日均線 {s50:,.2f}，只適合短打或觀望。" if rsi <= 30
                else f"空頭格局，避免承接。至少等站回 200 日均線 {s200:,.2f} 再重新評估。")
    elif st == "recovering":
        plan = f"底部轉強中。守住 200 日均線 {s200:,.2f} 就等 50 日均線上穿確認；跌回均線下則回到觀望。"
    elif st == "weakening":
        plan = f"趨勢轉弱警訊。需在近期收復 200 日均線 {s200:,.2f}，否則中期可能反轉，持有者宜減碼。"
    else:
        plan = "歷史資料不足，以短線價位與停損紀律為主。"
    if reg:
        bull = st in ("up", "recovering")
        if reg["score"] >= 25:
            tail = "順風。" if bull else "但個股明顯弱於大盤，留意資金流出。"
        elif reg["score"] <= -25:
            tail = "逆風，部位宜縮小、停損宜嚴。" if bull else "同步走弱，不宜逆勢抄底。"
        else:
            tail = "方向不明，以個股訊號為主。"
        plan += f"大盤環境{reg['label']}（{reg['score']:+d}），{tail}"
    head = f"{TREND_NAME[st]}｜RSI {rsi:.0f} {rt}"
    return {"headline": head, "trend": st, "paragraphs": P, "plan": plan}


# ---------------------------------------------------------------- market regime
def _trend(x):
    s50, s200 = sma(x, 50), sma(x, 200)
    return 0.5 * np.sign(x - s200) + 0.5 * np.sign(s50 - s200), s50, s200


def regime_label(x):
    if x >= 60:
        return "強勢多頭", "趨勢與突破策略最有利，可積極參與，但仍嚴守停損。", "80-100%"
    if x >= 25:
        return "風險偏好", "環境偏多，優先做多強勢股的回檔與突破設定。", "60-80%"
    if x > -25:
        return "中性震盪", "方向不明，只做 A 級訊號、降低部位、縮短持有期間。", "40-60%"
    if x > -60:
        return "風險趨避", "偏空環境，減少新多單，以短線超賣反彈與現金為主。", "20-40%"
    return "恐慌防守", "系統性風險升高，保留現金，避免承接下跌中的股票。", "0-20%"


def _assemble(comps, px, keep=504) -> dict:
    parts = pd.concat([s for *_, s, _ in comps], axis=1)
    weights = np.array([w for _, _, w, _, _ in comps])
    score = (parts.fillna(0) * weights).sum(axis=1)[parts.notna().all(axis=1)] * 100
    now = float(score.iloc[-1])
    prev = float(score.iloc[-6]) if len(score) > 6 else now
    label, posture, expo = regime_label(now)
    h = score.iloc[-keep:]
    return {"score": round(now), "delta5": round(now - prev), "label": label, "posture": posture, "exposure": expo,
            "comps": [{"name": n, "desc": d, "weight": w, "value": num(s.iloc[-1], 2) or 0.0, "reading": r}
                      for n, d, w, s, r in comps],
            "history": {"dates": dl(h.index), "score": rl(h, 1), "px": rl(px.reindex(h.index), 2)}}


def regime_us(C: pd.DataFrame) -> dict:
    C = C.reindex(C["SPY"].dropna().index).ffill()
    spy = C["SPY"]
    tr, _, s200 = _trend(spy)
    vix, term = C["^VIX"], C["^VIX"] / C["^VIX3M"]
    credit = vs_ma(C["HYG"] / C["LQD"])
    breadth = pd.concat([(C[t] > sma(C[t], 50)).astype(float).where(sma(C[t], 50).notna()) for t, _ in SECTORS],
                        axis=1).mean(axis=1)
    xly, iwm = vs_ma(C["XLY"] / C["XLP"]), vs_ma(C["IWM"] / C["SPY"])
    cu = vs_ma(C["HG=F"] / C["GC=F"])
    d10 = C["^TNX"] - C["^TNX"].shift(21)
    dxy = C["DX-Y.NYB"] / C["DX-Y.NYB"].shift(21) - 1
    L = lambda s: s.dropna().iloc[-1]
    comps = [
        ("趨勢", "S&P 500 與 50/200 日均線", 0.20, tr, f"{L(spy) / L(s200) - 1:+.1%}"),
        ("恐慌指數", "VIX 水位", 0.15, clip((20 - vix) / 7), f"{L(vix):.1f}"),
        ("期限結構", "VIX ÷ VIX 3 個月", 0.10, clip((0.95 - term) / 0.10), f"{L(term):.2f}"),
        ("信用", "高收益債 ÷ 投資級債", 0.15, clip(credit / 0.01), f"{L(credit):+.1%}"),
        ("廣度", "類股站上 50 日均線", 0.15, (breadth - 0.5) * 2, f"{L(breadth):.0%}"),
        ("風險胃納", "非必需÷必需、小型÷大型", 0.10, (clip(xly / 0.02) + clip(iwm / 0.02)) / 2, f"{L(xly):+.1%} / {L(iwm):+.1%}"),
        ("景氣", "銅 ÷ 黃金", 0.05, clip(cu / 0.03), f"{L(cu):+.1%}"),
        ("利率", "10 年殖利率月變動", 0.05, clip(-d10 / 0.3), f"{L(d10) * 100:+.0f}bp"),
        ("美元", "美元指數月變動", 0.05, clip(-dxy / 0.02), f"{L(dxy):+.1%}"),
    ]
    return _assemble(comps, spy)


def tile(s: pd.Series, t: str) -> dict:
    s = s.dropna()
    yld = t in YIELDS
    d = s.diff() if yld else s.pct_change()
    chg = d.iloc[-1] * (100 if yld else 1)  # yields move in basis points
    sd = d.iloc[-61:-1].std()
    return {"t": t, "name": NAMES.get(t, t), "last": num(s.iloc[-1], 3 if yld else 2), "chg": num(chg, 4),
            "kind": "bp" if yld else "pct", "w": ret(s, 5), "m": ret(s, 21),
            "z": num(d.iloc[-1] / sd, 2) if sd else 0.0, "spark": rl(s.iloc[-63:], 3),
            "date": s.index[-1].strftime("%Y-%m-%d")}


def perf_table(C, items) -> list:
    rows = []
    for t, name in items:
        s = C[t].dropna() if t in C else pd.Series(dtype=float)
        if len(s) < 70:
            continue
        prior = s[s.index.year < s.index[-1].year]
        rows.append({"t": t, "name": name, "1d": ret(s, 1), "1w": ret(s, 5), "1m": ret(s, 21), "3m": ret(s, 63),
                     "ytd": num(s.iloc[-1] / prior.iloc[-1] - 1) if len(prior) else None,
                     "above50": bool(s.iloc[-1] > sma(s, 50).iloc[-1])})
    return rows


def rrg(C, items, bench, tail=8, step=5) -> list:
    """Relative-rotation approximation: x = RS vs its 50-day mean, y = 10-day change of x (both centred on 100)."""
    out = []
    for t, name in items:
        if t not in C or bench not in C:
            continue
        rs = (C[t] / C[bench]).dropna()
        if len(rs) < 80:
            continue
        ratio = 100 * rs / sma(rs, 50)
        mom = 100 * ratio / ratio.shift(10)
        pts = pd.concat([ratio, mom], axis=1).dropna().iloc[::-step].iloc[:tail].iloc[::-1]
        x, y = pts.iloc[-1]
        quad = "領先" if x >= 100 and y >= 100 else "轉弱" if x >= 100 else "落後" if y < 100 else "改善"
        out.append({"t": t, "name": name, "pts": [[round(a, 2), round(b, 2)] for a, b in pts.values], "quad": quad})
    return out


def internals(C) -> dict:
    us = C.reindex(C["SPY"].dropna().index).ffill()
    w = us.iloc[-126:]
    pairs = [("非必需 ÷ 必需", "XLY", "XLP"), ("高收益 ÷ 投資級", "HYG", "LQD"), ("銅 ÷ 黃金", "HG=F", "GC=F"),
             ("小型 ÷ 大型", "IWM", "SPY")]
    ratios = [{"name": n, "series": rl(100 * (w[a] / w[b]) / (w[a] / w[b]).iloc[0], 2)} for n, a, b in pairs]
    curve = (us["^TNX"] - us["^IRX"]).iloc[-252:]
    term = lambda i: [num(us[k].iloc[i], 2) for k in ("^VIX9D", "^VIX", "^VIX3M")]
    return {"dates": dl(w.index), "ratios": ratios, "term": {"now": term(-1), "month": term(-22)},
            "curve": {"dates": dl(curve.index), "v": rl(curve, 3)}}


def brief(us, C, board, sectors) -> list:
    """Market note in plain language, built only from the numbers on the page."""
    us_c = C.reindex(C["SPY"].dropna().index).ffill()
    L = lambda t: float(us_c[t].iloc[-1])
    items = {i["t"]: i for g in board for i in g["items"]}
    fut = [items[t] for t in ("ES=F", "NQ=F", "RTY=F") if t in items and items[t]["chg"] is not None]
    spy, s200, s50 = L("SPY"), float(sma(us_c["SPY"], 200).iloc[-1]), float(sma(us_c["SPY"], 50).iloc[-1])
    vix, term = L("^VIX"), L("^VIX") / L("^VIX3M")
    vd = "處於低檔，情緒平穩" if vix < 15 else "在正常區間" if vix < 20 else "偏高，市場較緊張" if vix < 30 else "進入恐慌區"
    credit = next(c for c in us["comps"] if c["name"] == "信用")["value"]
    wk = "上升" if us["delta5"] > 0 else "下降" if us["delta5"] < 0 else "持平"
    P = [{"title": "總體", "text":
          f"{us['label']}（{us['score']:+d}，較上週{wk} {abs(us['delta5'])} 點）。S&P 500 位於 200 日均線"
          f"{'上' if spy > s200 else '下'}方 {abs(spy / s200 - 1):.1%}，"
          f"{'50 日均線在 200 日之上，多頭排列' if s50 > s200 else '50 日均線在 200 日之下，空頭排列'}。"
          f"VIX {vix:.1f}，{vd}；期限結構{'正常（遠月高於近月）' if term < 1 else '倒掛，短期避險需求升溫'}。"
          f"高收益債相對投資級債{'走強，信用市場偏樂觀' if credit > 0 else '走弱，信用市場轉趨保守'}。"}]

    if fut:
        avg = sum(i["chg"] for i in fut) / len(fut)
        tone = "期貨偏多，開盤可能走高" if avg > 0.003 else "期貨偏空，開盤可能承壓" if avg < -0.003 else "期貨平盤附近，開盤方向不明"
        P.append({"title": "指數期貨", "text": "、".join(f"{i['name']} {i['chg']:+.2%}" for i in fut)
                  + f"（{fut[0]['date']} 交易時段，相對前一交易日）。{tone}。"})

    if sectors:
        by = sorted(sectors, key=lambda r: r["1m"] if r["1m"] is not None else 0, reverse=True)
        lead, lag = by[:3], by[-3:][::-1]
        growth, defensive = {"XLK", "XLC", "XLY"}, {"XLU", "XLP", "XLV", "XLRE"}
        tone = ("資金偏好成長與景氣循環" if sum(r["t"] in growth for r in lead) >= 2
                else "資金轉向防禦類股" if sum(r["t"] in defensive for r in lead) >= 2 else "類股輪動沒有明確主軸")
        fmt = lambda rs: "、".join(f"{r['name']} {r['1m']:+.1%}" for r in rs)
        above = sum(r["above50"] for r in sectors)
        P.append({"title": "類股", "text": f"{above} / {len(sectors)} 個類股站上 50 日均線。近一月領漲：{fmt(lead)}；落後：{fmt(lag)}。{tone}。"})

    tnx, irx = L("^TNX"), L("^IRX")
    d10 = (tnx - float(us_c["^TNX"].iloc[-22])) * 100
    dxy, dxym = L("DX-Y.NYB"), L("DX-Y.NYB") / float(us_c["DX-Y.NYB"].iloc[-22]) - 1
    cu = next(c for c in us["comps"] if c["name"] == "景氣")["value"]
    P.append({"title": "利率與美元", "text":
              f"美債 10 年殖利率 {tnx:.2f}%（月變動 {d10:+.0f}bp），10 年減 3 個月利差 {tnx - irx:+.2f}%"
              f"{'，殖利率曲線倒掛' if tnx < irx else ''}。美元指數 {dxy:.1f}（月變動 {dxym:+.1%}）。"
              f"銅金比{'走升，景氣預期升溫' if cu > 0 else '走低，景氣預期降溫'}。"})

    sox, qqq, spy_m = float(vs_ma(us_c["^SOX"]).iloc[-1]), ret(us_c["QQQ"], 21), ret(us_c["SPY"], 21)
    iwm_m = ret(us_c["IWM"], 21)
    P.append({"title": "風格", "text":
              f"近一月 S&P 500 {spy_m:+.1%}、那斯達克 100 {qqq:+.1%}、羅素 2000 {iwm_m:+.1%}，"
              f"{'科技成長領先' if qqq > spy_m else '科技落後大盤'}，{'小型股跟上，漲勢擴散' if iwm_m >= spy_m else '小型股落後，漲勢集中在大型股'}。"
              f"費半相對 50 日均線 {sox:+.1%}，{'半導體動能延續' if sox > 0 else '半導體轉弱'}。"})

    odd = [i for g in board for i in g["items"] if abs(i["z"] or 0) >= 2]
    if odd:
        fmt_i = lambda i: f"{i['name']} {i['chg']:+.0f}bp" if i["kind"] == "bp" else f"{i['name']} {i['chg']:+.1%}"
        P.append({"title": "異常波動", "text": "、".join(f"{fmt_i(i)}（{i['z']:+.1f}σ）" for i in odd[:6])
                  + "。單日變動超過兩個標準差，代表市場正在重新定價，留意是否擴散。"})

    P.append({"title": "操作建議", "text": f"{us['posture']}建議總曝險 {us['exposure']}。"})
    return P


def _hold(entry: pd.Series, exit_: pd.Series) -> pd.Series:
    pos, out = 0, []
    for e, x in zip(entry.to_numpy(dtype=bool), exit_.to_numpy(dtype=bool)):
        pos = 1 if e else 0 if x else pos
        out.append(pos)
    return pd.Series(out, index=entry.index, dtype=float)


# ---------------------------------------------------------------- 趨勢動能前五: the strategy the paper account trades
# Each month-end close: score = mean of the 1/3/6/12-month returns, hold the 5 best with a positive score at 20% each,
# the rest stays in cash. On lists picked without hindsight it roughly matches SPY's Sharpe with much smaller drawdowns
# (MOM_RESEARCH, corrected 2026-10-25); its big token-list numbers are selection bias. In the fund it is the steady,
# uncorrelated half next to crypto trend.
TOKENS = {"SPY": "SPYX", "QQQ": "QQQX", "AAPL": "AAPLX", "AMZN": "AMZNX", "GOOGL": "GOOGLX", "META": "METAX",
          "NVDA": "NVDAX", "TSLA": "TSLAX", "SLV": "SLVX", "USO": "USOX", "GLD": "PAXG"}  # Pionex spot, USDT quoted
MOM_LB, MOM_TOP = (21, 63, 126, 252), 5
FEE = 0.0005  # Pionex spot fee per side


def momentum(C: pd.DataFrame) -> pd.DataFrame:
    """Average of the 1, 3, 6 and 12-month returns; NaN until an asset has a year of history."""
    return sum(C / C.shift(n) - 1 for n in MOM_LB) / len(MOM_LB)


def mom_targets(score: pd.Series, top: int = MOM_TOP) -> dict:
    s = score.dropna()
    s = s[s > 0].sort_values(ascending=False).head(top)
    return {t: 1.0 / top for t in s.index}


def month_ends(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last bar of every completed month (the final bar only counts once the next month has a bar)."""
    m = idx.to_period("M")
    return idx[:-1][m[:-1] != m[1:]]


def mom_backtest(C: pd.DataFrame, cost: float = 2 * FEE, top: int = MOM_TOP):
    """Rebalance at each month-end close (tokens trade 24/7, so the close is tradable); weights drift in between.
    cost is per unit traded: fee plus slippage. Returns (equity, [(date, targets)], turnover per year)."""
    S, R = momentum(C), C.pct_change().fillna(0.0).to_numpy()
    ends, cols = set(month_ends(C.index)), list(C.columns)
    w, out, turn, book = np.zeros(len(cols)), np.zeros(len(C)), 0.0, []
    for i, d in enumerate(C.index):
        if i:
            g = float(w @ R[i])
            out[i] = g
            if 1 + g > 0:
                w = w * (1 + R[i]) / (1 + g)
        if d in ends:
            tg = mom_targets(S.loc[d], top)
            new = np.array([tg.get(c, 0.0) for c in cols])
            tr = float(np.abs(new - w).sum())
            out[i] -= tr * cost
            turn += tr
            w = new
            book.append((d, tg))
    return pd.Series(np.cumprod(1 + out), C.index), book, turn / max(len(C) / DAYS, 1e-9)


def walk_book(levels, qty: float):
    """Fill qty against best-first [(price, size)] levels. Returns (filled qty, average price)."""
    got = paid = 0.0
    for p, s in levels:
        take = min(s, qty - got)
        got, paid = got + take, paid + take * p
        if got >= qty - 1e-12:
            break
    return got, (paid / got if got else 0.0)


def plan_orders(pos: dict, mid: dict, cash: float, targets: dict, min_usd: float = 10.0) -> list:
    """Orders that move holdings to target weights; sells first so the buys can use the cash."""
    eq = cash + sum(q * mid[t] for t, q in pos.items())
    out = []
    for t in sorted(set(pos) | set(targets)):
        delta = targets.get(t, 0.0) * eq - pos.get(t, 0.0) * mid[t]
        if abs(delta) < min_usd:
            continue
        if delta < 0:
            out.append({"token": t, "side": "SELL", "qty": pos[t] if not targets.get(t) else -delta / mid[t]})
        else:
            out.append({"token": t, "side": "BUY", "usd": delta})
    return sorted(out, key=lambda o: o["side"] != "SELL")


# Research log for the strategy above (run 2026-10-25, 10 bps per side, monthly at the close).
MOM_RESEARCH = {
    "universes": [  # same rule on lists picked with and without hindsight; spy = buy & hold SPY over the same years
        {"name": "Pionex 代幣池（11 檔）", "since": 2007, "cagr": 0.294, "sharpe": 1.22, "mdd": -0.32, "spy_cagr": 0.108, "spy_sharpe": 0.62, "spy_mdd": -0.55, "bias": True},
        {"name": "代幣池去掉 NVDA、TSLA", "since": 2007, "cagr": 0.191, "sharpe": 1.02, "mdd": -0.27, "spy_cagr": 0.108, "spy_sharpe": 0.62, "spy_mdd": -0.55, "bias": True},
        # top-25 lists as known at the time, later losers kept (Citi, AIG, Altria, SLB ...); the first round's lists had
        # dropped Citi/AIG and added AMZN/HD with hindsight, which flattered momentum (18.5% / 1.00 Sharpe on 2010).
        {"name": "2010 年底市值前 25 大（含花旗、斯倫貝謝）", "since": 2011, "cagr": 0.147, "sharpe": 0.81, "mdd": -0.32, "spy_cagr": 0.141, "spy_sharpe": 0.86, "spy_mdd": -0.34, "bias": False},
        {"name": "2004 年底市值前 25 大（含花旗、AIG）", "since": 2006, "cagr": 0.104, "sharpe": 0.62, "mdd": -0.41, "spy_cagr": 0.110, "spy_sharpe": 0.64, "spy_mdd": -0.55, "bias": False},
        {"name": "9 大類股 ETF + 黃金", "since": 2006, "cagr": 0.100, "sharpe": 0.76, "mdd": -0.19, "spy_cagr": 0.110, "spy_sharpe": 0.64, "spy_mdd": -0.55, "bias": False},
    ],
    "replay": {"start": "2025-10-24", "end": "2026-10-23", "token": 0.296, "model": 0.293, "spy": 0.134, "track_bp": 4.3},
    "rejected": [
        ("每月只抱最強 3 檔", "代幣池回測年化 42%，但換成 2010 年大型股名單，夏普值就輸給 SPY；成交從收盤改成隔天開盤，年化也少掉約 10 個百分點。好看的數字來自事後挑選的股票池。"),
        ("大盤跌破 200 日線轉現金", "三組沒有事後偏差的股票池夏普值全部下降，回撤也只有一組變小。"),
        ("每週檢查、轉弱就賣", "來回被洗，五組股票池裡有四組的夏普值變差。"),
        ("週末代幣價差套利", "週末代幣漲跌對週一開盤只有部分預測力（斜率 0.73），淡化週末漲跌的勝率約五成，扣掉手續費沒有優勢。"),
        ("RSI(2) 短線超賣", "SPY、QQQ 上年化只有 2% 左右，大部分時間空手。"),
    ],
}


# ---------------------------------------------------------------- 策略機器人: one researched rule per asset on a Pionex perp
# Researched 2026-10-25 (see BOT_RESEARCH). Each rule returns the exposure decided at every daily close:
# +1 = long the whole account, -1 = short it, 0 = flat; fractions come from volatility sizing.
def rsi_wilder(c: pd.Series, n: int) -> pd.Series:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def bot_btc(c: pd.Series) -> pd.Series:
    """Long above the 50-day; short below it only in a bear stack (50-day under 200-day); sized to 40% annual vol, max 1x."""
    m50, m200 = c.rolling(50).mean(), c.rolling(200).mean()
    d = pd.Series(np.where(c > m50, 1.0, np.where((c < m50) & (m50 < m200), -1.0, 0.0)), c.index)
    size = (0.40 / (c.pct_change().rolling(20).std() * math.sqrt(365))).clip(upper=1.0)
    return (d * size).where(m200.notna(), 0.0).fillna(0.0)


def bot_lite(c: pd.Series) -> pd.Series:
    """Hold while the 10-day is above the 50-day; also buy sharp dips (RSI(2) < 25) until the close regains the 5-day."""
    trend = c.rolling(10).mean() > c.rolling(50).mean()
    dip = _hold(rsi_wilder(c, 2) < 25, c > c.rolling(5).mean()) > 0
    return (trend | dip).astype(float).where(c.rolling(50).mean().notna(), 0.0)


def bot_mu(c: pd.Series) -> pd.Series:
    """Hold while the close is above the 150-day average."""
    m = c.rolling(150).mean()
    return (c > m).astype(float).where(m.notna(), 0.0)


BOTS = {
    "btc": {"name": "BTC 趨勢多空", "data": "BTC-USD", "symbol": "BTC_USDT_PERP", "session": "utc", "ann": 365, "cost": 0.0007,
            "rule": bot_btc, "desc": "收盤站上 50 日均線就做多；跌破 50 日線、而且 50 日線低於 200 日線（空頭排列）時做空；其餘時間空手。部位依 20 日波動率調整，目標年化波動 40%，最多 1 倍。"},
    "lite": {"name": "LITE 順勢加低接", "data": "LITE", "symbol": "LITEX_USDT_PERP", "session": "us", "ann": 252, "cost": 0.0008,
             "rule": bot_lite, "desc": "10 日均線在 50 日均線之上就持有；另外 RSI(2) 跌破 25 的急跌也買進，收盤站回 5 日均線就出場。只做多、1 倍。"},
    "mu": {"name": "MU 150 日趨勢", "data": "MU", "symbol": "MUX_USDT_PERP", "session": "us", "ann": 252, "cost": 0.0008,
           "rule": bot_mu, "desc": "收盤在 150 日均線之上就持有，跌破就出場。只做多、1 倍。"},
}


def bar_ends(idx: pd.DatetimeIndex, session: str) -> pd.DatetimeIndex:
    """When each daily bar closes, in UTC: crypto at the next 00:00 UTC, US stocks at 16:00 New York."""
    if session == "utc":
        return (idx + pd.Timedelta(days=1)).tz_localize("UTC")
    return (idx + pd.Timedelta(hours=16)).tz_localize("America/New_York").tz_convert("UTC")


def funding_per_bar(prints: pd.Series, ends: pd.DatetimeIndex, avg_per_bar: float) -> np.ndarray:
    """Funding prints summed into the bar whose holding period (previous close, this close] contains them.
    Bars before the perp listed get the long-run average, so old history still pays a realistic carry."""
    out = np.zeros(len(ends))
    if prints is None or prints.empty:
        return out + avg_per_bar
    pos = ends.searchsorted(prints.index, side="left")
    ok = pos < len(ends)
    np.add.at(out, pos[ok], prints.to_numpy()[ok])
    out[: ends.searchsorted(prints.index.min())] = avg_per_bar
    return out


def bot_backtest(c: pd.Series, expo: pd.Series, cost: float, fund: np.ndarray):
    """Exposure decided at close t earns t->t+1; costs on exposure changes; longs pay funding, shorts receive it."""
    r = c.pct_change().fillna(0.0)
    held = expo.shift(1).fillna(0.0)
    net = held * r - expo.diff().abs().fillna(expo.abs()) * cost - held * fund
    return (1 + net).cumprod(), held


def ann_metrics(eq: pd.Series, ann: int) -> dict:
    """CAGR / Sharpe / drawdown with the asset's own calendar (crypto trades 365 days a year)."""
    r = eq.pct_change().dropna()
    if len(r) < 2 or eq.iloc[0] <= 0:
        return {}
    vol = float(r.std() * math.sqrt(ann))
    return {k: num(v) for k, v in {"total": eq.iloc[-1] / eq.iloc[0] - 1, "cagr": (eq.iloc[-1] / eq.iloc[0]) ** (ann / len(r)) - 1,
                                   "vol": vol, "sharpe": r.mean() * ann / vol if vol else 0.0,
                                   "mdd": float((eq / eq.cummax() - 1).min())}.items()}


def bot_reading(b: str, c: pd.Series) -> dict:
    """Plain-language state of a bot's rule at the last close, for the page."""
    x = float(c.iloc[-1])
    if b == "btc":
        m50, m200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
        vol = float(c.pct_change().rolling(20).std().iloc[-1] * math.sqrt(365))
        state = "多頭：收盤在 50 日線上，做多" if x > m50 else "空頭排列：做空" if m50 < m200 else "跌破 50 日線但還不是空頭排列：空手"
        lv = [("收盤", x), ("50 日線", m50), ("200 日線", m200)]
        return {"state": state, "levels": [(k, num(v, 2)) for k, v in lv], "extra": f"20 日年化波動 {vol:.0%}，部位上限 {min(1, 0.4 / vol):.2f} 倍"}
    if b == "lite":
        m10, m50, m5 = (c.rolling(n).mean().iloc[-1] for n in (10, 50, 5))
        r2 = float(rsi_wilder(c, 2).iloc[-1])
        dip = bool(_hold(rsi_wilder(c, 2) < 25, c > c.rolling(5).mean()).iloc[-1])
        state = ("趨勢向上（10 日線在 50 日線上）：持有" if m10 > m50 else "急跌低接中：收盤站回 5 日線就出場" if dip
                 else "趨勢轉弱：空手，等 RSI(2) 跌破 25 再低接")
        return {"state": state, "levels": [("收盤", num(x, 2)), ("10 日線", num(m10, 2)), ("50 日線", num(m50, 2)), ("5 日線", num(m5, 2))],
                "extra": f"RSI(2) {r2:.0f}（低於 25 觸發低接）"}
    m = c.rolling(150).mean().iloc[-1]
    return {"state": "收盤在 150 日線上：持有" if x > m else "跌破 150 日線：空手", "levels": [("收盤", num(x, 2)), ("150 日線", num(m, 2))],
            "extra": f"距離 150 日線 {x / m - 1:+.1%}"}


# Research log for the bots (2026-10-25). Last year = 2025-10-24 .. 2026-10-23. Long run = listing (or 2003) .. 2025-10-23.
# Every candidate paid fees + slippage and real Pionex funding where it exists. "kept" = beat buy & hold on long-run
# Sharpe AND kept most of the last year (or beat it when buy & hold lost) AND long-run drawdown better than -75%.
BOT_RESEARCH = {
    "btc": {"tested": 184, "kept": 46, "since": 2015,
            "alt": ("只做多、不放空", "近一年 +17.1%，長期夏普 1.73，可以用 Pionex 現貨 API 自動執行"),
            "hindsight": ("75 日線多空、2 倍槓桿", 1.082, -0.959)},
    "lite": {"tested": 136, "kept": 2, "since": 2016,
             "alt": ("只做 RSI(2) 低接", "近一年 +347%，但長期年化不到 2%，大部分時間空手"),
             "hindsight": ("RSI(2) 低接、2 倍槓桿", 13.507, -0.842)},
    "mu": {"tested": 136, "kept": 7, "since": 2004,
           "alt": ("100 日線版本", "近一年 +282%，長期夏普 0.39，比 150 日線略差"),
           "hindsight": ("90 日動能多空、2 倍槓桿", 12.713, -0.999)},
}


# ---------------------------------------------------------------- 多策略組合: US momentum (spot tokens) + crypto trend (perps), 1.5x
# Researched 2026-10-25 (FUND_RESEARCH). The two sleeves are uncorrelated (weekly corr -0.08), so the mix carries
# more return per unit of risk than either alone, and a moderate 1.5x keeps the 5-year odds of a 50% drawdown near zero.
CRYPTO = ["BTC", "ETH", "SOL", "XRP", "ADA", "BNB", "LTC", "XMR", "ZEC", "NEAR", "DOGE", "ICP", "AVAX", "DOT", "LINK"]
FUND = {"lev": 1.5, "w_us": 0.6, "w_crypto": 0.4, "coin_vol": 0.5, "fin": 0.10, "perp_fund": 0.10, "cost": 0.001}


def crypto_vote(C):
    """-1..+1: the close against its 20/50/100-day averages (works on a frame or a single series)."""
    return sum(np.sign(C / C.rolling(n).mean() - 1) for n in (20, 50, 100)) / 3


def crypto_weights(C: pd.DataFrame) -> pd.DataFrame:
    """Per coin: crypto_vote sized to 50% annual volatility (max 1x), split equally across coins with 200+ days of
    history. Long and short (perps)."""
    vote = crypto_vote(C)
    vol = C.pct_change().rolling(30).std() * math.sqrt(365)
    ok = C.notna().cumsum() >= 200
    n = ok.sum(axis=1).replace(0, np.nan)
    return (vote.where(ok, 0.0) * (FUND["coin_vol"] / vol).clip(upper=1.0)).div(n, axis=0).fillna(0.0)


def crypto_sleeve(C: pd.DataFrame) -> pd.Series:
    """Daily (calendar) returns of the crypto sleeve: weights set at close t earn t->t+1, minus trading costs and perp funding
    (longs pay, shorts receive the long-run average rate)."""
    W = crypto_weights(C)
    held = W.shift(1).fillna(0.0)
    gross = (held * C.pct_change().fillna(0.0)).sum(axis=1)
    turn = (W - held).abs().sum(axis=1)
    carry = held.sum(axis=1) * FUND["perp_fund"] / 365
    return gross - turn * FUND["cost"] - carry


def fund_backtest(C_us: pd.DataFrame, C_cr: pd.DataFrame, lev: float = FUND["lev"]) -> pd.DataFrame:
    """Daily book on US sessions: weekend crypto P&L rolls into the next session. Spot bought beyond 100% of equity
    pays financing; crypto perps already pay funding inside their sleeve."""
    us_eq, _, _ = mom_backtest(C_us)
    us = us_eq.pct_change().fillna(0.0)
    cr = crypto_sleeve(C_cr)
    cal = us.index
    pos = cal.searchsorted(cr.index, side="left")
    ok = pos < len(cal)
    crd = (1 + cr[ok]).groupby(cal[pos[ok]]).prod() - 1
    D = pd.DataFrame({"us": us, "crypto": crd.reindex(cal).fillna(0.0)})
    w_us, w_cr = FUND["w_us"], FUND["w_crypto"]
    D["fund"] = lev * (w_us * D.us + w_cr * D.crypto) - max(lev * w_us - 1, 0) * FUND["fin"] / 252
    return D


FUND_RESEARCH = {
    "window": ("2018-06-01", "2026-10-23"),
    "sleeves": [  # unlevered, 2018-06..2026-10
        {"name": "美股動能前五（現貨代幣）", "cagr": 0.327, "sharpe": 1.29, "mdd": -0.284},
        {"name": "加密貨幣多空趨勢（含已下市的幣）", "cagr": 0.246, "sharpe": 0.87, "mdd": -0.320},
        {"name": "加密貨幣多空趨勢（現在可交易的 15 檔）", "cagr": 0.296, "sharpe": 0.99, "mdd": -0.417},
    ],
    "corr": -0.08,
    "leverage": [  # 60/40 mix, daily book; boot = 5-year block bootstrap of weekly returns (risk-parity mix)
        {"lev": 1.0, "cagr": 0.324, "sharpe": 1.58, "mdd": -0.189, "p_dd50": 0.000},
        {"lev": 1.5, "cagr": 0.504, "sharpe": 1.58, "mdd": -0.275, "p_dd50": 0.005},
        {"lev": 2.0, "cagr": 0.659, "sharpe": 1.53, "mdd": -0.358, "p_dd50": 0.074},
        {"lev": 3.0, "cagr": 0.806, "sharpe": 1.32, "mdd": -0.551, "p_dd50": 0.516},
    ],
    # Round 2 (2026-10-25): the same fund rebuilt from lists with no hindsight at all: US momentum on the top-25 market
    # caps as known at the time, crypto trend on the top coins of 2017-2021 including the ones that died.
    "honest": [
        {"name": "2010 年底前 25 大 + 含已下市的幣", "cagr": 0.341, "sharpe": 1.29, "mdd": -0.290},
        {"name": "2004 年底前 25 大 + 含已下市的幣", "cagr": 0.316, "sharpe": 1.26, "mdd": -0.312},
    ],
    "validation": {
        "family": {"n": 135, "min": 0.99, "median": 1.29, "max": 1.47},  # honest Sharpe of every nearby parameter set
        "pbo": 0.636,  # CSCV, 16 blocks: picking the in-sample best would not beat the median -> parameters are noise
        "dsr": {"n100": 0.887, "n500": 0.755},  # deflated Sharpe: odds the honest edge is not luck after N trials
        "min_trl": {"zero": 1.6, "spy": 11.1},  # years of live record to prove Sharpe > 0 / > SPY at 95%
        "boot": {"p_dd30": 0.326, "p_dd50": 0.011, "y1": [-0.10, 0.14, 0.34, 0.59, 1.02]},  # 5y bootstrap, 1y pct 5/25/50/75/95
        "oos_crypto": {"window": "2015-06 – 2018-05", "cagr": 0.669, "sharpe": 1.46, "mdd": -0.342, "btc_sharpe": 1.89},
        "cta_sharpe": 0.06,  # the same trend rule on 16 traditional ETFs 2008-2026: no edge outside crypto
    },
    "peers": [  # reported, unaudited; "cagr" is the compound rate unless noted
        {"name": "文藝復興 Medallion", "period": "1988–2018", "ret": 0.391, "note": "扣費後算術平均；波動約 20%，夏普約 1.9。不對外募資"},
        {"name": "Citadel Wellington", "period": "1990–2023", "ret": 0.196, "note": "扣費後年化；2008 年虧損約 55%"},
        {"name": "D.E. Shaw Composite", "period": "2025", "ret": 0.185, "note": "單一年度"},
        {"name": "Millennium", "period": "2025", "ret": 0.105, "note": "單一年度，波動極低"},
        {"name": "Citadel Wellington", "period": "2025", "ret": 0.102, "note": "單一年度"},
        {"name": "避險基金綜合指數（HFR）", "period": "2025", "ret": 0.124, "note": "2009 年以來最好的一年"},
    ],
    "rejected": [
        ("資金費率套利（現貨多＋合約空）", "166 組配對全測，夏普值很高（約 3），但年化只有 2.5% 到 4.4%：Pionex 多數合約的資金費率不夠高，扣掉資金占用和成本就沒了。"),
        ("加密貨幣強弱輪動（買最強 5 檔）", "年化 77%，但大部分來自 2021 年一年（+2,030%），2024 到 2026 年是 -2%、+5%、-8%，近年已失效。"),
        ("每年換成去年最好的參數", "滾動前進測試年化只剩 9.6%、回撤 -51%。三條均線一起投票反而最穩，不必挑參數。"),
        ("2 倍以上槓桿", "2 倍時 5 年內出現 50% 回撤的機率約 7%，3 倍超過一半。報酬多出來的部分不值得爆倉風險。"),
        ("動能部位按波動率縮放", "學術上能改善動能策略，但在 4 組股票池上夏普值全部下降（例如 2010 年名單 0.81 → 0.70）。"),
        ("整體波動率目標（動態槓桿）", "槓桿隨近期波動調整，夏普值只變動 ±0.04，在雜訊範圍內，不值得多一套會讓部位每天變動的機制。"),
        ("美股代幣合約資金費率套利", "近 90 天美股合約的資金費率已降到年化 3% 到 8%，全部配對常態持有只有年化 1.5%、夏普 0.46，還碰過單月 -5.4%。"),
        ("同一套趨勢規則用在傳統資產", "16 檔 ETF（股、債、商品、匯率）2008 到 2026 年夏普只有 0.06。這套規則的優勢來自加密貨幣特有的強趨勢，不是放諸四海皆準。"),
        ("用即時資料做盤中停損", "過去 2 年每小時資料測試：盤中虧到 1.5 到 3 倍日波動就出場，夏普值只變動 -0.04 到 +0.04，最大回撤沒有改善。盤中急動之後延續和反轉差不多（41 個市場、104 天、1,454 次急動），停損常常賣在低點。即時資料用在監控與警報，策略維持每日收盤決策。"),
        ("更快的 4 小時趨勢當第三個部位", "同一套投票規則用 4 小時 K 線：換手每年 234 倍，扣成本後年化 -16%、夏普 -0.41，和日線趨勢的相關係數 0.43，分散效果也不好。趨勢規則在日線上才有效。"),
        ("資金費率當反向指標", "2023 到 2026 年 20 檔主流幣：資金費極端之後 3 天，扣掉大盤的反向報酬不顯著（t 值約 1.6）；照資金費高低做多空，每年交易成本約 57%，連成本都賺不回來。"),
        ("網格機器人", "20 檔主流幣 2 年、21 檔美股合約 14 個月，每兩天開一個網格（7 或 14 天，區間 ±1 到 2 倍波動、手續費 0.05%），約 12.5 萬次模擬：平均報酬接近 0（-0.7% 到 +0.2%），勝率約 6 成但最差 5% 會虧 6% 到 18%，長期輸給單純持有；BTC 在 200 日線下時更差。網格是在賣波動率，沒有額外優勢。"),
        ("加密空頭市場做空反彈", "幣價在 200 日線下、RSI(2) 衝高時放空、跌回 5 日線回補：每一種設定都虧，最差一筆 -260%，逆勢的軋空太猛。"),
        ("趨勢做空與美股超跌放進同一個帳戶", "2018 到 2026 年整體帳戶模擬：只做加密趨勢做多與超跌時夏普約 2.1；加入趨勢做空（即使只用四分之一風險）降到 1.5 到 1.6，美股超跌共用風險額度時降到 1.45，所以做空只追蹤不推薦、美股訊號另給獨立的小額度。"),
        ("4 小時線超跌反彈", "近兩年 20 檔幣：4 小時 RSI(2) 跌破 5 或 10 就買、站回 5 根均線出場，平均每筆 -0.1%（968 筆），成本吃光優勢；同期日線版本 +2.3%（t 值 4.3）。超跌反彈只在日線有效。"),
        ("資金費率擁擠度濾網", "2020 到 2026 年用 Binance 資金費率當擁擠度：趨勢單和超跌單在高資金費率時只略差，分年份看不一致、統計上不顯著，不值得多一條規則。"),
    ],
}


# ---------------------------------------------------------------- 即時雷達: where each signal would flip at today's close
def what_if(rule, c: pd.Series, p: float) -> float:
    """The rule's reading if today's bar closed at p (appended after the last completed bar)."""
    x = pd.concat([c, pd.Series([p], [c.index[-1] + pd.Timedelta(days=1)])])
    return float(rule(x).iloc[-1])


def flip_levels(rule, c: pd.Series, px: float, span: float = 0.3, step: float = 0.005) -> dict:
    """Nearest closes above and below px at which a discrete rule (vote, long/flat/short) would read differently today.
    Rule-agnostic: a coarse scan then bisection on the production rule itself, so warm-ups, RSI and holds are exact.
    Returns {"now": reading, "up": {"px", "to"}, "down": {"px", "to"}}; a side is missing when it is beyond ±span."""
    c = c.dropna().iloc[-400:]  # every rule here needs < 260 bars of warm-up
    now = what_if(rule, c, px)
    out = {"now": now}
    for d, side in ((1, "up"), (-1, "down")):
        prev = px
        for k in range(1, int(span / step) + 1):
            p = px * (1 + d * k * step)
            if abs(what_if(rule, c, p) - now) > 1e-9:
                lo, hi = prev, p
                for _ in range(18):  # 0.5% bracket -> well under 1 bp
                    m = (lo + hi) / 2
                    lo, hi = (m, hi) if abs(what_if(rule, c, m) - now) <= 1e-9 else (lo, m)
                out[side] = {"px": hi, "to": what_if(rule, c, hi)}
                break
            prev = p
    return out
