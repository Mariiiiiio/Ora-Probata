"""R8b: is the crypto dip edge real outside today's survivors? By year, by universe (streamed 20 vs coins that are no
longer in the top list), with the live rule (BTC above its 200-day, RSI(2) < 5, coin above its 200-day, 10-day cap)."""
import sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
from r1_crypto import NOW  # noqa: E402
from r2_us import first, rsi  # noqa: E402
from sim import atr, simulate  # noqa: E402
D = Path(__file__).parent / "data"
cr = {k: f[f.index >= "2017-01-01"] for k, f in pd.read_pickle(D / "crypto.pkl").items() if len(f[f.index >= "2017-01-01"]) >= 300}
btc = cr["BTC"].Close
up = btc > btc.rolling(200).mean()
rows = []
for k, f in cr.items():
    c = f.Close
    cond = (c > c.rolling(200).mean()) & (rsi(c, 2) < 5) & up.reindex(f.index).ffill().fillna(False)
    for t in simulate(f, first(cond).to_numpy(), 1, (c > c.rolling(5).mean()).to_numpy(), atr(f).to_numpy(), max_hold=10, fee=0.0007, fund=0.10 / 365):
        rows.append({"coin": k, "now": k in NOW, "y": t["t"].year, "ret": t["ret"], "hold": t["hold"]})
T = pd.DataFrame(rows)
g = T.groupby(["now", "y"]).ret.agg(["size", "mean", lambda x: (x > 0).mean()]).round(4)
g.columns = ["n", "avg", "win"]
print(g.unstack(0).to_string())
print("\nall:", T.groupby("now").ret.agg(["size", "mean", "median"]).round(4).to_dict("index"))
print("2018+:", T[T.y >= 2018].groupby("now").ret.agg(["size", "mean", "median"]).round(4).to_dict("index"))
print("worst 8:", T.sort_values("ret").head(8)[["coin", "y", "ret"]].values.tolist())
