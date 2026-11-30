"""R8f: tune the core account (crypto trend A/B + dips; no shorts, no US) at the account level: grade risk scales and
total heat. Few, sensible variants only; both universes; halves reported."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).parent))
import r8_portfolio as P8  # noqa: E402
import r8e_budgets as B  # noqa: E402
from r1_crypto import NOW  # noqa: E402

OFF = {"trendC": 0, "rsi2": 0, "rsi2C": 0}
rows = []
for label, crypto in (("串流", {k: v for k, v in P8.CR.items() if k in NOW}), ("廣泛", P8.CR)):
    cands = P8.candidates(crypto, {})
    for nm, sc, heat in (("A1 B.5 D.5（現行）", {"trendA": 1, "trendB": .5, "cdip": .5}, 6.0), ("A1 B1 D1", {"trendA": 1, "trendB": 1, "cdip": 1}, 6.0),
                         ("A1 B.5 D1", {"trendA": 1, "trendB": .5, "cdip": 1}, 6.0), ("A1 B1 D.5", {"trendA": 1, "trendB": 1, "cdip": .5}, 6.0),
                         ("A1.5 B.5 D.5", {"trendA": 1.5, "trendB": .5, "cdip": .5}, 6.0),
                         ("現行・總風險 8%", {"trendA": 1, "trendB": .5, "cdip": .5}, 8.0), ("現行・總風險 10%", {"trendA": 1, "trendB": .5, "cdip": .5}, 10.0),
                         ("現行・總風險 4%", {"trendA": 1, "trendB": .5, "cdip": .5}, 4.0)):
        rows.append({"universe": label, "variant": nm, **B.account(cands, heat_cr=heat, heat_us=0.0, scale={**OFF, **sc})})
pd.set_option("display.width", 200)
print(pd.DataFrame(rows).round(3).to_string(index=False))
