<p align="center">
  <img src="docs/brand/logo.svg" alt="Ora Probata" width="380">
</p>

<h3 align="center">先證明優勢，再看訊號。</h3>

<p align="center"><i>Ora Probata</i>：拉丁語「被證明的優勢」</p>

<p align="center">
  美股與加密市場的證據優先投資工作站：即時雷達、交易計畫、模擬帳戶、公司事件與 AI 研究，全部跑在你自己的電腦上。<br>
  <sub><b>Evidence-first investing workstation</b> · Real-time radar · Research-gated signals · Self-hosted</sub>
</p>

<p align="center">
  <a href="#快速開始"><img alt="快速開始" src="https://img.shields.io/badge/%E5%BF%AB%E9%80%9F%E9%96%8B%E5%A7%8B-3%20%E8%A1%8C%E6%8C%87%E4%BB%A4-0b7a75?style=for-the-badge"></a>
  <a href="#產品導覽"><img alt="產品導覽" src="https://img.shields.io/badge/%E7%94%A2%E5%93%81%E5%B0%8E%E8%A6%BD-7%20%E5%80%8B%E9%A0%81%E9%9D%A2-17202b?style=for-the-badge"></a>
  <a href="#研究引擎"><img alt="研究引擎" src="https://img.shields.io/badge/%E7%A0%94%E7%A9%B6%E5%BC%95%E6%93%8E-45%20%E8%BC%AA%E9%A9%97%E8%AD%89-a86a12?style=for-the-badge"></a>
</p>

<p align="center">
  <a href="#適合誰">適合誰</a> ·
  <a href="#一天怎麼用">一天怎麼用</a> ·
  <a href="#系統架構">系統架構</a> ·
  <a href="#常見問題">常見問題</a> ·
  <a href="#路線圖">路線圖</a> ·
  <b>繁體中文</b> · <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-realtime%20SSE-009688?logo=fastapi&logoColor=white">
  <img alt="Powered by gs-quant" src="https://img.shields.io/badge/powered%20by-gs--quant-0b7a75">
  <img alt="Self-hosted" src="https://img.shields.io/badge/self--hosted-macOS-lightgrey?logo=apple">
  <img alt="Paper trading only" src="https://img.shields.io/badge/trading-paper%20only-a86a12">
</p>

<p align="center"><img src="docs/images/today.png" alt="Ora Probata 今日總覽" width="920"></p>

---

## 為什麼是 Ora Probata

多數訊號工具只告訴你「現在該買」。Ora Probata 先回答另一個問題：**這個訊號過去真的有效嗎？**

<table>
<tr>
<td width="33%" valign="top">

### 🧪 證據先行
每個訊號上線前都要通過回測、前後半段一致性檢查、樣本外驗證，以及實際交易標的上的重測。45 輪研究裡，大多數點子被淘汰，只有站得住的留下。

</td>
<td width="33%" valign="top">

### ⚡ 秒級即時
Pionex WebSocket 每秒更新 52 檔報價，每 20 秒掃描約 900 個市場。急漲急跌、觸發價被穿越、嚴重公司事件，幾秒內推播到桌面與手機。

</td>
<td width="33%" valign="top">

### 🔁 自我檢討
每晚 21:00 自動復盤：每筆平倉都和研究預期對帳。策略表現落後時，學習規則會自動減半或暫停，**只會降低風險，不會自己加碼**。

</td>
</tr>
</table>

## 關鍵數字

| 45 輪 | ~900 | 1 秒 | 0 筆差異 | 37 個 |
|:---:|:---:|:---:|:---:|:---:|
| 策略研究回合 | 每 20 秒掃描的市場 | 即時報價與停損檢查間隔 | 三支回放測試與研究模擬的對帳差異 | API 端點 |

## 適合誰

| 你是 | Ora Probata 幫你做的事 |
|---|---|
| **兼顧美股與加密的個人投資者** | 一個畫面同時看美股、Pionex 股票永續合約與主流加密貨幣，24 小時盯盤交給雷達 |
| **想把策略做扎實的量化愛好者** | 回測、樣本外驗證、即時回放對帳一路做完，看得到每個策略在實戰中是否接近研究 |
| **重視基本面的研究型投資者** | SEC 申報與財報自動整理，AI 研究員依固定方法產生附來源的報告 |
| **不想被雜訊淹沒的忙碌上班族** | 告警分四級，只有需要行動的才推播；每晚一份復盤讓你五分鐘掌握一天 |

## 和一般訊號工具有什麼不同

| | 一般訊號工具 | Ora Probata |
|---|---|---|
| 訊號從哪來 | 指標條件一成立就通知 | 只上線通過回測、樣本外與實際標的重測的規則 |
| 報酬怎麼說 | 常展示最好看的回測 | 報誠實重建後的數字，淘汰的策略也列出來 |
| 進場之後 | 由你自己追蹤 | 自動產生停損、出場與部位，追蹤到平倉並記分 |
| 表現變差時 | 繼續發訊號 | 學習規則自動減半或暫停該策略 |
| 資料放在哪 | 廠商的雲端 | 你自己的電腦，所有狀態都是本機檔案 |
| 需要交易所金鑰嗎 | 常需要 | 不需要，只用公開行情，且只做模擬交易 |

## 一天怎麼用

| 時間 | 打開哪裡 | 你會看到 |
|---|---|---|
| ☀️ 早上 07:30 | 手機推播、**今日** | 晨報：新計畫與持有部位、24 小時內的財報、接近訊號價位的標的；今日頁再補上嚴重公司事件與最新復盤 |
| 📈 盤中 | **即時雷達** | 只在策略翻轉、帳戶回撤或市場急變時被通知，其餘時間不用盯盤 |
| 🔍 想研究一檔股票 | **個股分析** | 技術面、財報旗標與 AI 對話；需要時一鍵產生成長股報告 |
| 🌙 晚上 21:00 | 手機推播、**復盤** | 今天每筆平倉的對帳結果、各策略的實戰表現，以及學習規則有沒有動作 |

## 產品導覽

### 即時雷達：市場一動，你就知道
把注意力集中在「現在要注意的事」：哪個策略快要翻轉、哪個帳戶接近回撤門檻、月底換股預告。每則告警分成 critical／action／watch／info 四級，只有真正需要行動的才推播。

<img src="docs/images/radar.png" alt="即時雷達" width="100%">

### 個股分析：技術面、財報與 AI 研究員在同一頁
K 線疊上歷史訊號標記、關鍵價位與預期波動區間。財報分頁合併 Yahoo 與 SEC XBRL，自動標出一次性項目、現金流與財報陷阱；也可以用你自己的 Claude Code 訂閱和每檔股票對話，或產生附來源的成長股研究報告。

<img src="docs/images/chart.png" alt="個股分析" width="100%">

### 模擬帳戶：用真實盤口驗證，而不是用想像
三種研究過的策略各自用 Pionex 即時盤口模擬成交，計入手續費與資金費。目的很單純：看實戰績效是否接近研究。

<img src="docs/images/sim.png" alt="模擬帳戶" width="100%">

<table>
<tr>
<td width="50%" valign="top">

#### 公司事件
SEC 8-K 每 10 分鐘、新聞每 30 分鐘掃描一次，自動分級，嚴重事件即時推播。

<img src="docs/images/events.png" alt="公司事件">

</td>
<td width="50%" valign="top">

#### 每日復盤
每筆平倉與研究規則對帳；Claude 寫的短評裡，每個數字都會和原始紀錄核對。

<img src="docs/images/review.png" alt="每日復盤">

</td>
</tr>
<tr>
<td width="50%" valign="top">

#### 股票清單
觀察清單的報酬、相對強度、技術狀態、最近事件與下次財報，一張表看完。

<img src="docs/images/stocks.png" alt="股票清單">

</td>
<td width="50%" valign="top">

#### 隨身版
完整支援手機寬度，底部導覽列一指切換七個頁面。

<p align="center"><img src="docs/images/mobile.png" alt="手機版" width="230"></p>

</td>
</tr>
</table>

## 系統架構

<p align="center"><img src="docs/architecture.svg" alt="Ora Probata 系統架構圖" width="100%"></p>

程式都在 `ora_probata/` 套件裡。資料由左往右流：外部來源 → 擷取層 → 決策核心 → FastAPI → 網頁與推播。`radar.py` 是整個系統的樞紐；`engine.py`、`learn.py`、`fundamentals.py` 不依賴其他模組，可以單獨測試。所有狀態都存成 `data/` 底下的 JSON／JSONL 檔案，不需要資料庫。

<details>
<summary><b>模組一覽</b></summary>

| 模組 | 職責 |
|---|---|
| `app.py` | FastAPI 伺服器（SSE `/api/live`）與資料層；`data/server.lock` 確保只有一個實例在跑背景工作 |
| `radar.py` | 每 1 秒檢查衝擊、翻轉機率、價格提醒與停損；每 20 秒掃描訊號並開計畫 |
| `stream.py` | 一條 Pionex WebSocket 連線，訂閱 52 檔五檔深度，p50 延遲約 75 ms |
| `engine.py` | 純函數技術分析，以 gs-quant 為計算核心 |
| `plans.py` | 進場、停損、出場、部位、下單卡片，以及離線期間的 K 線補算 |
| `learn.py` | 版本化學習規則：只會自動降低風險，恢復與升級都要達到統計門檻 |
| `fund.py` `paper.py` `bots.py` | 1.5 倍多策略組合、美股動能前五、三個策略機器人 |
| `news.py` | SEC 8-K／10-Q／10-K 與公司新聞的掃描與分級 |
| `fundamentals.py` | Yahoo 季報與 SEC XBRL 合併、財報旗標 |
| `review.py` | 每晚 21:00 的復盤 |
| `chat.py` | 個股 AI 對話、自動整理筆記、成長股報告 |
| `web/` | 無框架單頁前端，ECharts 繪圖 |

完整的架構、開發時間軸與研究結論在 [`docs/architecture.html`](docs/architecture.html)（下載後用瀏覽器開啟）。

</details>

## 研究引擎

**Ora Probata** 是拉丁語「被證明的優勢」：*ora* 是邊緣、邊界，也就是交易裡的 edge；*probata* 是 *probare*（證明、檢驗）的完成分詞。只有被證明過的優勢，才配出現在你的畫面上。

| 上線中的策略 | 平均每筆 | 測過但淘汰 | 原因 |
|---|---|---|---|
| 加密趨勢投票 A 級 | +8.9% | 固定停利 | Sharpe 減半 |
| 加密逢低買進 A／B | +3.9% / +3.3% | 網格機器人（12.5 萬次模擬） | 扣費後約 0 |
| 美股 RSI(2) 分級逢低 | +0.67% | 資金費率套利 | 每年 2.5–4.4% |
| 財報跳空續漲（PEAD） | +3.3% | 2 倍槓桿 | 長期回撤 −84% 起 |
| 週末回補（半倉） | +0.42%（樣本外） | 商品、月初效應、非財報跳空 | 無優勢 |

**我們如何對待自己的數字：**
- 多策略組合的回測年化原本是 50–54%。去掉選股的後見之明、保留下市標的重建後，對外只報誠實估計的 **32–34%**。
- 兩個看起來很好的濾網後來被撤回，因為它們用到了進場當下還看不到的資料。從此每個濾網都必須能在進場那根 K 棒上算出來。
- 三支回放測試用真實 K 線驅動正式程式碼，再和研究模擬逐筆對帳，目前差異為 0。

## 快速開始

**需求**：macOS、[uv](https://docs.astral.sh/uv/)、git。想使用 AI 對話與研究報告，另外要安裝並登入 [Claude Code](https://claude.com/claude-code)。不需要任何交易所 API 金鑰。

```sh
git clone https://github.com/Mariiiiiio/ora-probata.git
cd ora-probata
./install.sh          # 下載 gs-quant、建立環境、設定常駐
```

完成後打開 <http://127.0.0.1:8811>。

<details>
<summary><b>其他安裝方式</b></summary>

**只想先試用、不要常駐**

```sh
git clone --depth 1 --branch release-2.2.1 https://github.com/goldmansachs/gs-quant.git gs-quant
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
./start.sh
```

**讓家裡其他裝置（手機、平板）也能開**

```sh
./install.sh lan      # 會要求設定網頁密碼
```

**搬到常駐主機**：步驟見 [`DEPLOY.md`](DEPLOY.md)。

</details>

<details>
<summary><b>設定</b></summary>

| 環境變數 | 預設 | 用途 |
|---|---|---|
| `HOST` / `PORT` | `127.0.0.1` / `8811` | 監聽位址 |
| `QD_PASSWORD` | 無 | 開放到區網時必填，網頁用 HTTP Basic 驗證 |
| `QD_SEC_UA` | `QuantDesk personal research tool` | 呼叫 SEC EDGAR 的 User-Agent |
| `QD_SEC` | 開 | 設為 `0` 關閉 SEC 資料 |
| `QD_CLAUDE` | `~/.local/bin/claude`，再找 PATH | Claude Code 執行檔路徑 |
| `QD_CHAT_MODEL` | Claude Code 預設 | 對話與報告使用的模型 |

手機推播使用 [ntfy](https://ntfy.sh)：在「即時雷達 → 通知設定」填入一個隨機頻道名稱，手機 ntfy App 訂閱同名頻道即可。預設不推播。

</details>

<details>
<summary><b>成長股報告的分析框架</b></summary>

成長股報告依一份成長股分析框架評分，這份框架屬於第三方，不隨 repo 發布。想使用報告功能，請把自己的框架放在 `growth-stock-analyzer/`：`SKILL.md` 加上 `references/` 底下的 `scoring.md`、`data-verification.md`、`valuation.md`，程式讀取的章節與表格見 `ora_probata/chat.py`。沒有框架時，報告按鈕會顯示「找不到方法檔」，其他功能照常運作。

</details>

## 常見問題

<details>
<summary><b>會幫我自動下單嗎？</b></summary>

不會。Ora Probata 只做模擬交易，不需要也不保存任何交易所金鑰。交易計畫會寫成清楚的下單步驟，要不要執行由你決定。

</details>

<details>
<summary><b>需要付費的資料源嗎？</b></summary>

不需要。行情來自 Yahoo Finance 與 Pionex 公開 API，財報與申報來自 SEC EDGAR。只有 AI 對話與研究報告會使用你自己的 Claude Code 訂閱額度，報告在額度接近上限時會自動停下。

</details>

<details>
<summary><b>電腦關機或睡眠時怎麼辦？</b></summary>

雷達會暫停，即時告警會漏掉。醒來後系統會用 Pionex K 線補算離線期間的成交與停損，復盤也會記下離線時間。想要 24 小時運作，請用 `./install.sh` 部署到常駐主機，步驟見 [`DEPLOY.md`](DEPLOY.md)。

</details>

<details>
<summary><b>回測數字可信嗎？</b></summary>

我們刻意保守：去掉選股的後見之明、保留下市標的、每個濾網都必須能在進場那根 K 棒上算出來，並用三支回放測試確認正式程式與研究逐筆一致。即使如此，回測仍不代表未來績效。

</details>

<details>
<summary><b>支援哪些平台？</b></summary>

目前在 macOS 上使用。推播依賴 `osascript`，常駐依賴 launchd 與 `caffeinate`。網頁介面可以在同一個區網的手機與平板上開啟。

</details>

<details>
<summary><b>還有哪些已知限制？</b></summary>

- Yahoo Finance 偶爾在收盤後回傳 NaN 或空資料，資料層會重試並拒絕過短的歷史。
- Pionex 官方 API 只能下現貨單，股票永續合約只有行情。
- 美股假日表（`radar.US_HOLIDAYS`）是手動維護的，目前到 2028 年。

</details>

<details>
<summary><b>Ora Probata 是怎麼來的？</b></summary>

Ora Probata 的前身是個人研究專案 **invest_gs**（產品名 Quant Desk），從 2026 年 10 月開始開發：

| 階段 | 內容 |
|---|---|
| 起點 | 以 gs-quant 離線數學加上 Yahoo 行情，做出市場狀態與交易設定 |
| 即時化 | 模擬帳戶、策略機器人、多策略組合；即時雷達與 WebSocket 報價 |
| 計畫化 | 訊號自動變成交易計畫；三支回放測試確保程式和研究一致 |
| 研究化 | 財報分析、AI 個股對話、SEC 資料與成長股報告 |
| 自省化 | 每日復盤與只降風險的學習規則；頁面收斂為 7 個核心頁 |
| 事件化 | SEC 8-K 與新聞掃描、嚴重事件推播，並在沒看過的資料上重新量測 |

為了相容既有部署，內部識別碼保留舊名：常駐服務 `com.quantdesk.server`、環境變數前綴 `QD_`、ntfy 頻道預設前綴 `quantdesk-`。

</details>

## 路線圖

- [x] 即時雷達、交易計畫、模擬帳戶、每日復盤
- [x] SEC 8-K／10-Q／10-K 事件掃描與手機推播
- [ ] 部署到 24 小時常駐主機，消除筆電睡眠造成的離線
- [ ] 累積約 12 個週末的樣本外資料後，重新評估週末回補策略
- [ ] 量測 8-K 從申報到推播的實際延遲
- [ ] 支援 macOS 以外的平台（推播與常駐目前依賴 `osascript` 與 launchd）

---

<p align="center">
  <b>準備好讓每個訊號都先通過驗證了嗎？</b><br><br>
  <a href="#快速開始"><img alt="立即開始" src="https://img.shields.io/badge/%E7%AB%8B%E5%8D%B3%E9%96%8B%E5%A7%8B-.%2Finstall.sh-0b7a75?style=for-the-badge"></a>
</p>

> [!WARNING]
> **風險聲明**：Ora Probata 僅供研究與學習。所有交易都是模擬交易，程式不會對任何交易所下真實訂單。文中的報酬率來自回測與模擬，不代表未來績效，也不構成任何投資建議。投資有風險，請自行判斷。

## 授權

以 [MIT 授權](LICENSE) 發布。

<p align="center"><sub>Built on <a href="https://github.com/goldmansachs/gs-quant">gs-quant</a> · Market data from Yahoo Finance and Pionex public APIs · SEC data from EDGAR</sub></p>
