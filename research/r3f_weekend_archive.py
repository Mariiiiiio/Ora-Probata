"""R3f: the weekend fade's live rule on every weekend the server has archived (data/weekend_5m/, one file per Monday,
5-minute candles of all stock perps; Pionex keeps them for about a month only). The rule was fixed before these
weekends, so each new one is out of sample: the first 5-minute close 2.5% from Friday's official close (and 2.5% away
five minutes earlier too) between Saturday 12:00 and Sunday 17:00 New York, faded; take-profit half way back, stop at
three times the move, out Monday 09:00; 0.16% costs. Per weekend and in total, all triggers and the first two per
weekend (what the US budget usually fits). Usage: python research/r3f_weekend_archive.py"""
import warnings
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import sys

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).parent.parent))
from ora_probata import plans  # noqa: E402  (the live rule, one implementation: plans.weekend_trade)

warnings.filterwarnings("ignore")
ET = ZoneInfo("America/New_York")
ARCH = Path(__file__).parent.parent / "data" / "weekend_5m"


if __name__ == "__main__":
    weeks = sorted(ARCH.glob("*.pkl"))
    data = {p.stem: pd.read_pickle(p) for p in weeks}
    names = sorted({s[:-11] for d in data.values() for s in d})
    Y = yf.download(names, period="1y", auto_adjust=False, progress=False, group_by="ticker", threads=True)
    rows = []
    for mon_s, d in data.items():
        mon = datetime.fromisoformat(mon_s).replace(hour=9, tzinfo=ET)
        for s, bars in d.items():
            t = s[:-11]
            try:
                yc = Y[t]["Close"].dropna()
            except KeyError:
                continue
            fri = yc[yc.index < pd.Timestamp(mon.date()) - pd.Timedelta(days=2)]
            if not len(fri) or (pd.Timestamp(mon.date()) - fri.index[-1]).days > 4:
                continue  # no official close on the Friday (holiday, bad data)
            ref = float(fri.iloc[-1])
            if tr := plans.weekend_trade(bars, ref, mon):
                rows.append({"mon": mon_s, "sym": t, "t": pd.Timestamp(tr["t0"], unit="ms", tz="UTC").tz_convert(ET), "dev": tr["dev"],
                             "ret": tr["ret"], "why": tr["why"]})
    T = pd.DataFrame(rows).dropna(subset=["ret"]).sort_values("t")
    T["rank"] = T.groupby("mon").cumcount()
    pd.set_option("display.width", 200)
    print(f"weekends {len(data)}, perps per weekend {[len(d) for d in data.values()]}")
    g = T.groupby("mon").agg(n=("ret", "size"), avg=("ret", "mean"), win=("ret", lambda x: (x > 0).mean()),
                             first2=("ret", lambda x: x[T.loc[x.index, "rank"] < 2].mean()))
    print(g.round(4).to_string())
    wk = T.groupby("mon").ret.mean()
    print(f"\nall: n={len(T)} avg={T.ret.mean():+.4f} win={(T.ret > 0).mean():.2f} exits {T.why.value_counts().to_dict()} | "
          f"weekend-clustered t {wk.mean() / (wk.std(ddof=1) / np.sqrt(len(wk))):.2f}" if len(wk) > 2 else "")
    f2 = T[T["rank"] < 2]
    print(f"first two per weekend: n={len(f2)} avg={f2.ret.mean():+.4f} win={(f2.ret > 0).mean():.2f}")
    print("research expectation (r3/r3d): +0.42% to +0.67% a trade, 78-84% won")
