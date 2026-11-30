"""Research data: Yahoo daily OHLCV, cached as pickles in research/data. Run once: python research/load.py"""
import sys
from pathlib import Path

import pandas as pd
import yfinance as yf

D = Path(__file__).parent / "data"
# today's 20 streamed coins plus coins that faded or died, so trend rules are not tested on winners only
CRYPTO = ["BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "ADA", "LINK", "AVAX", "DOT", "LTC", "BCH", "TRX", "XMR", "ZEC", "NEAR", "ICP",
          "XLM", "ETC", "EOS", "BSV", "NEO", "DASH", "IOTA", "XEM", "WAVES", "ZIL", "VET", "ALGO", "ATOM", "FIL", "THETA", "MKR",
          "AAVE", "COMP", "SUSHI", "CRV", "SNX", "YFI", "FTM", "MATIC", "FTT", "LUNA1", "OMG", "QTUM", "ONT", "ICX", "LSK", "BAT", "ENJ",
          "MANA", "SAND", "AXS", "CHZ", "KSM", "EGLD", "HBAR", "XTZ", "ZRX", "KNC"]
YF_ALIAS = {"SUI": "SUI20947-USD", "HYPE": "HYPE32196-USD", "UNI": "UNI7083-USD", "IOTA": "MIOTA-USD"}
STOCKS = ["SPY", "QQQ", "AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "TSM", "NFLX", "PLTR", "COIN",
          "MSTR", "MU", "LITE", "CRCL", "SLV", "USO"]  # the Pionex stock perps
BROAD = ["ORCL", "CRM", "ADBE", "INTC", "CSCO", "QCOM", "TXN", "IBM", "AMAT", "LRCX", "KLAC", "ADI", "MRVL", "SMCI", "ANET",
         "JPM", "BAC", "WFC", "GS", "MS", "C", "V", "MA", "AXP", "BRK-B", "UNH", "JNJ", "LLY", "PFE", "MRK", "ABBV", "TMO", "ABT",
         "WMT", "COST", "HD", "LOW", "MCD", "NKE", "SBUX", "KO", "PEP", "PG", "DIS", "CMCSA", "T", "VZ", "XOM", "CVX", "COP", "SLB",
         "CAT", "DE", "BA", "GE", "HON", "UPS", "LMT", "RTX", "UBER", "SHOP", "SQ", "PYPL", "ROKU", "SNOW", "NOW", "INTU", "PANW",
         "CRWD", "DDOG", "NET", "ZS", "TTD", "ABNB", "DASH", "RBLX", "HOOD", "SOFI", "RIVN", "LCID", "NIO", "BABA", "PDD", "JD",
         "IWM", "DIA", "SMH", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "GLD", "TLT", "EEM", "ARKK"]


def fetch(tickers: list, start: str) -> dict:
    df = yf.download(tickers, start=start, auto_adjust=True, progress=False, threads=True, group_by="ticker")
    out = {}
    for t in tickers:
        try:
            f = df[t][["Open", "High", "Low", "Close", "Volume"]].dropna(subset=["Close"])
        except KeyError:
            continue
        f = f[(f.Close > 0) & (f.High >= f.Low)]
        if len(f) >= 250:
            out[t] = f
    return out


if __name__ == "__main__":
    D.mkdir(exist_ok=True)
    if "crypto" in sys.argv[1:] or len(sys.argv) == 1:
        names = CRYPTO + ["SUI", "HYPE", "UNI"]
        yt = {c: YF_ALIAS.get(c, f"{c}-USD") for c in names}
        got = fetch(list(yt.values()), "2014-01-01")
        cr = {c: got[t] for c, t in yt.items() if t in got}
        pd.to_pickle(cr, D / "crypto.pkl")
        print("crypto", len(cr), sorted(cr))
    if "us" in sys.argv[1:] or len(sys.argv) == 1:
        us = fetch(STOCKS + BROAD, "2004-01-01")
        pd.to_pickle(us, D / "us.pkl")
        print("us", len(us), "missing", sorted(set(STOCKS + BROAD) - set(us)))
