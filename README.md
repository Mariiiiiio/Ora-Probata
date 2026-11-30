<p align="center">
  <img src="docs/brand/logo.svg" alt="Ora Probata" width="380">
</p>

<h3 align="center">Prove the edge first. Then read the signal.</h3>

<p align="center"><i>Ora Probata</i>: Latin for "the proven edge"</p>

<p align="center">
  An evidence-first investing workstation for US stocks and crypto: live radar, trade plans, paper accounts, company events and AI research, all running on your own computer.<br>
  <sub><b>Evidence-first investing workstation</b> · Real-time radar · Research-gated signals · Self-hosted</sub>
</p>

<p align="center">
  <a href="#quick-start"><img alt="Quick start" src="https://img.shields.io/badge/Quick%20start-3%20commands-0b7a75?style=for-the-badge"></a>
  <a href="#product-tour"><img alt="Product tour" src="https://img.shields.io/badge/Product%20tour-7%20pages-17202b?style=for-the-badge"></a>
  <a href="#research-engine"><img alt="Research engine" src="https://img.shields.io/badge/Research-45%20rounds-a86a12?style=for-the-badge"></a>
</p>

<p align="center">
  <a href="#who-its-for">Who it's for</a> ·
  <a href="#a-day-with-ora-probata">A day with Ora Probata</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#roadmap">Roadmap</a> ·
  <b>English</b> · 
  <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-realtime%20SSE-009688?logo=fastapi&logoColor=white">
  <img alt="Powered by gs-quant" src="https://img.shields.io/badge/powered%20by-gs--quant-0b7a75">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-macOS-lightgrey?logo=apple">
  <img alt="Paper trading only" src="https://img.shields.io/badge/trading-paper%20only-a86a12">
</p>

<p align="center"><img src="docs/images/en/today.png" alt="Ora Probata Today page" width="920"></p>

<p align="center"><sub>Screenshots show the interface with English labels; the app itself ships in Traditional Chinese.</sub></p>

---

## Why Ora Probata

Most signal tools tell you "buy now". Ora Probata answers a different question first: **did this signal ever actually work?**

<table>
<tr>
<td width="33%" valign="top">

### 🧪 Evidence first
Every signal must pass a backtest, a first-half versus second-half consistency check, out-of-sample validation and a retest on the instruments you can actually trade. Across 45 research rounds most ideas were rejected; only the ones that held up remain.

</td>
<td width="33%" valign="top">

### ⚡ Real time
The Pionex WebSocket updates 52 quotes every second, and about 900 markets are scanned every 20 seconds. Sharp moves, crossed trigger prices and severe company events reach your desktop and phone within seconds.

</td>
<td width="33%" valign="top">

### 🔁 Self-reviewing
A review runs every night at 21:00 and reconciles each closed trade with its research expectation. When a strategy falls behind, the learning rules halve or pause it automatically. **They only ever lower risk; they never add to it.**

</td>
</tr>
</table>

## Key numbers

| 45 | ~900 | 1 s | 0 | 37 |
|:---:|:---:|:---:|:---:|:---:|
| research rounds | markets scanned every 20 s | quote and stop check interval | differences between three replay tests and the research simulation | API endpoints |

## Who it's for

| You are | What Ora Probata does for you |
|---|---|
| **An individual investor in both US stocks and crypto** | One screen for US stocks, Pionex stock perpetuals and major coins, with the radar watching the market around the clock |
| **A quant hobbyist who wants solid strategies** | Backtests, out-of-sample checks and live replay reconciliation in one place, so you can see whether each strategy behaves in practice the way it did in research |
| **A fundamentals-driven researcher** | SEC filings and financials organized for you, plus an AI researcher that writes sourced reports with a fixed method |
| **Busy and tired of noise** | Alerts come in four levels and only actionable ones are pushed; one nightly review tells you what happened in five minutes |

## How it differs from typical signal tools

| | Typical signal tools | Ora Probata |
|---|---|---|
| Where signals come from | An indicator condition fires | Only rules that passed backtests, out-of-sample tests and retests on tradable instruments |
| How returns are reported | Often the best-looking backtest | Honestly rebuilt numbers, with rejected strategies listed too |
| After entry | You track it yourself | Stop, exit and size are generated, tracked to the close and scored |
| When performance slips | Signals keep coming | Learning rules halve or pause that strategy |
| Where your data lives | The vendor's cloud | Your own computer; all state is local files |
| Exchange keys | Often required | Not needed: public market data only, and paper trading only |

## A day with Ora Probata

| When | Where | What you see |
|---|---|---|
| ☀️ 07:30 | Phone push, **Today** | Morning brief: new plans and open positions, earnings in the next 24 hours, names close to their signal prices. The Today page adds severe company events and the latest review |
| 📈 Market hours | **Live radar** | You are notified only when a strategy flips, an account draws down or the market moves sharply; the rest of the time you don't need to watch |
| 🔍 Researching a stock | **Stock analysis** | Technicals, financial flags and AI chat; one click generates a growth-stock report |
| 🌙 21:00 | Phone push, **Review** | Each closed trade reconciled, how every strategy is doing live, and whether the learning rules acted |

## Product tour

### Live radar: know when the market moves
Focus on "what needs attention now": which strategy is about to flip, which account is near its drawdown limit, and the month-end rebalance preview. Every alert is graded critical, action, watch or info, and only the ones that need action are pushed.

<img src="docs/images/en/radar.png" alt="Live radar" width="100%">

### Stock analysis: technicals, financials and an AI researcher on one page
Candles carry historical signal markers, key price levels and expected volatility ranges. The financials tab merges Yahoo and SEC XBRL and flags one-off items, cash flow and accounting traps. You can also chat about each stock using your own Claude Code subscription, or generate a sourced growth-stock report.

<img src="docs/images/en/chart.png" alt="Stock analysis" width="100%">

### Paper accounts: validated against real order books
Three researched strategies are each simulated against the live Pionex order book, including fees and funding. The goal is simple: see whether live results come close to the research.

<img src="docs/images/en/sim.png" alt="Paper accounts" width="100%">

<table>
<tr>
<td width="50%" valign="top">

#### Company events
SEC 8-K filings every 10 minutes and news every 30 minutes, graded automatically; severe events are pushed immediately.

<img src="docs/images/en/events.png" alt="Company events">

</td>
<td width="50%" valign="top">

#### Daily review
Every closed trade is reconciled with its research rule, and every number in Claude's summary is checked against the raw records.

<img src="docs/images/en/review.png" alt="Daily review">

</td>
</tr>
<tr>
<td width="50%" valign="top">

#### Watchlist
Returns, relative strength, technical state, latest events and next earnings for your watchlist in one table.

<img src="docs/images/en/stocks.png" alt="Watchlist">

</td>
<td width="50%" valign="top">

#### On your phone
Works at phone width, with a bottom bar to switch between all seven pages.

<p align="center"><img src="docs/images/en/mobile.png" alt="Phone layout" width="230"></p>

</td>
</tr>
</table>

## Architecture

<p align="center"><img src="docs/architecture.en.svg" alt="Ora Probata architecture" width="100%"></p>

The code lives in the `ora_probata/` package. Data flows left to right: external sources → ingestion → decision core → FastAPI → web pages and push alerts. `radar.py` is the hub; `engine.py`, `learn.py` and `fundamentals.py` depend on no other module and can be tested on their own. All state is stored as JSON and JSONL files under `data/`; there is no database.

<details>
<summary><b>Modules</b></summary>

| Module | Responsibility |
|---|---|
| `app.py` | FastAPI server (SSE `/api/live`) and data layer; `data/server.lock` makes sure only one instance runs the background work |
| `radar.py` | Every second: shocks, flip odds, price alerts and stops; every 20 seconds: scan signals and open plans |
| `stream.py` | One Pionex WebSocket connection subscribed to 52 symbols at depth 5, p50 latency about 75 ms |
| `engine.py` | Pure technical analytics with gs-quant as the math core |
| `plans.py` | Entry, stop, exit, size, order tickets, and candle-based catch-up for offline periods |
| `learn.py` | Versioned learning rules: automatic changes only lower risk; restoring or promoting needs statistical evidence |
| `fund.py` `paper.py` `bots.py` | 1.5x multi-strategy fund, US momentum top five, three strategy bots |
| `news.py` | SEC 8-K, 10-Q and 10-K plus company news, scanned and graded |
| `fundamentals.py` | Yahoo quarterly statements merged with SEC XBRL, financial flags |
| `review.py` | The nightly 21:00 review |
| `chat.py` | AI stock chat, automatic notes, growth-stock reports |
| `web/` | Framework-free single-page front end drawn with ECharts |

The full project map (architecture, development timeline, research results) is in [`docs/architecture.html`](docs/architecture.html), in Traditional Chinese; download it and open it in a browser.

</details>

## Research engine

**Ora Probata** is Latin for "the proven edge": *ora* means an edge or border, the trader's edge; *probata* is the perfect participle of *probare*, to prove or to test. Only an edge that has been proven deserves a place on your screen.

| Live strategies | Avg per trade | | Tested and rejected | Why |
|---|---|---|---|---|
| Crypto trend vote, grade A | +8.9% | | Fixed take-profits | Sharpe cut in half |
| Crypto dip buying, A / B | +3.9% / +3.3% | | Grid bots (125k simulations) | About 0 after fees |
| US RSI(2) graded dips | +0.67% | | Funding-rate carry | 2.5–4.4% a year |
| Post-earnings drift (PEAD) | +3.3% | | 2x leverage | Long-run drawdowns from −84% |
| Weekend reversal (half size) | +0.42% (out of sample) | | Commodities, turn of month, non-earnings gaps | No edge |

**How we treat our own numbers:**
- The multi-strategy fund backtested at 50–54% a year. Rebuilt without hindsight in stock selection and with delisted names kept, the honest estimate we report is **32–34%**.
- Two filters that looked great were withdrawn because they used data not yet available at entry. Since then, every filter must be computable on the entry bar.
- Three replay tests drive the production code with real candles and reconcile it trade by trade with the research simulation; the current difference is zero.

## Quick start

**Requirements**: macOS, [uv](https://docs.astral.sh/uv/) and git. For AI chat and research reports, also install and sign in to [Claude Code](https://claude.com/claude-code). No exchange API keys are needed.

```sh
git clone https://github.com/Mariiiiiio/ora-probata.git
cd ora-probata
./install.sh          # fetches gs-quant, builds the environment, sets up the always-on service
```

Then open <http://127.0.0.1:8811>.

<details>
<summary><b>Other ways to install</b></summary>

**Try it without the always-on service**

```sh
git clone --depth 1 --branch release-2.2.1 https://github.com/goldmansachs/gs-quant.git gs-quant
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
./start.sh
```

**Open it from other devices at home (phone, tablet)**

```sh
./install.sh lan      # asks you to set a web password
```

**Move to an always-on host**: see [`DEPLOY.md`](DEPLOY.md) (Traditional Chinese).

</details>

<details>
<summary><b>Settings</b></summary>

| Environment variable | Default | Purpose |
|---|---|---|
| `HOST` / `PORT` | `127.0.0.1` / `8811` | Listen address |
| `QD_PASSWORD` | none | Required when serving to the local network; the web page uses HTTP Basic auth |
| `QD_SEC_UA` | `QuantDesk personal research tool` | User-Agent sent to SEC EDGAR |
| `QD_SEC` | on | Set to `0` to turn SEC data off |
| `QD_CLAUDE` | `~/.local/bin/claude`, then PATH | Path to the Claude Code binary |
| `QD_CHAT_MODEL` | Claude Code default | Model for chat and reports |

Phone push uses [ntfy](https://ntfy.sh): enter a random channel name under Live radar → Notification settings, then subscribe to the same name in the ntfy app. Push is off by default.

</details>

<details>
<summary><b>Growth report framework</b></summary>

The growth report scores a stock with a third-party growth-stock framework that is not distributed with this repo. To use the report, put your own framework in `growth-stock-analyzer/`: a `SKILL.md` plus `scoring.md`, `data-verification.md` and `valuation.md` under `references/`; `ora_probata/chat.py` shows which sections and tables it reads. Without a framework the report button says the method file is missing, and everything else works as usual.

</details>

## FAQ

<details>
<summary><b>Does it place orders for me?</b></summary>

No. Ora Probata only paper-trades and never needs or stores exchange keys. Trade plans are written as clear order steps; whether to act on them is your call.

</details>

<details>
<summary><b>Do I need paid data?</b></summary>

No. Prices come from Yahoo Finance and Pionex public APIs, filings and financials from SEC EDGAR. Only AI chat and research reports use your own Claude Code subscription, and a report stops on its own when your usage nears the limit.

</details>

<details>
<summary><b>What happens when my computer sleeps or shuts down?</b></summary>

The radar pauses and live alerts are missed. When it wakes, the system replays Pionex candles to settle fills and stops from the offline period, and the review records the downtime. For 24/7 operation, deploy to an always-on host with `./install.sh`; see [`DEPLOY.md`](DEPLOY.md).

</details>

<details>
<summary><b>Can I trust the backtest numbers?</b></summary>

We are deliberately conservative: no hindsight in stock selection, delisted names kept, every filter computable on the entry bar, and three replay tests confirming that production code matches the research trade by trade. Even so, a backtest is not a promise of future returns.

</details>

<details>
<summary><b>Which platforms are supported?</b></summary>

macOS for now. Push notifications rely on `osascript`, the always-on service on launchd and `caffeinate`. The web interface opens on phones and tablets on the same network.

</details>

<details>
<summary><b>Any other known limits?</b></summary>

- Yahoo Finance sometimes returns NaN or empty data right after the close; the data layer retries and refuses histories that are too short.
- The official Pionex API only places spot orders; stock perpetuals are market data only.
- The US holiday calendar (`radar.US_HOLIDAYS`) is maintained by hand and currently runs through 2028.

</details>

<details>
<summary><b>Where did Ora Probata come from?</b></summary>

Ora Probata grew out of a personal research project, **invest_gs** (product name Quant Desk), started in October 2026:

| Stage | What was built |
|---|---|
| Start | gs-quant offline math plus Yahoo prices for market regime and trade setups |
| Real time | Paper accounts, strategy bots, the multi-strategy fund; live radar and WebSocket quotes |
| Plans | Signals turned into trade plans automatically; three replay tests keep code and research in line |
| Research | Financial analysis, AI stock chat, SEC data and growth-stock reports |
| Reflection | Nightly review and risk-only learning rules; pages narrowed to seven core views |
| Events | SEC 8-K and news scanning, severe-event push, re-measured on unseen data |

For compatibility with existing installs, internal identifiers keep the old name: the `com.quantdesk.server` service, the `QD_` environment prefix and the `quantdesk-` ntfy channel prefix.

</details>

## Roadmap

- [x] Live radar, trade plans, paper accounts, nightly review
- [x] SEC 8-K, 10-Q and 10-K event scanning with phone push
- [ ] Deploy to an always-on host to remove laptop-sleep downtime
- [ ] Re-evaluate the weekend reversal after about 12 weekends of out-of-sample data
- [ ] Measure the real delay from 8-K filing to push
- [ ] Support platforms beyond macOS (push and the service currently rely on `osascript` and launchd)

---

<p align="center">
  <b>Ready to make every signal prove itself first?</b><br><br>
  <a href="#quick-start"><img alt="Get started" src="https://img.shields.io/badge/Get%20started-.%2Finstall.sh-0b7a75?style=for-the-badge"></a>
</p>

> [!WARNING]
> **Risk disclaimer**: Ora Probata is for research and learning only. All trading is simulated; the software never places real orders on any exchange. Returns shown come from backtests and simulations, do not represent future performance, and are not investment advice. Investing involves risk; make your own decisions.

## License

Released under the [MIT License](LICENSE).

<p align="center"><sub>Built on <a href="https://github.com/goldmansachs/gs-quant">gs-quant</a> · Market data from Yahoo Finance and Pionex public APIs · SEC data from EDGAR</sub></p>
