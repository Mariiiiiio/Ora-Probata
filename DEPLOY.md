# 搬到 Mac mini（24 小時運作）

## 1. 複製整個資料夾
把整個 `invest_gs` 資料夾複製到 Mac mini，**包含 `data/` 和 `research/data/`**：

- `data/`：實戰紀錄（交易計畫、平倉成績）、每日復盤（`data/review/`）、模擬帳戶、週末 K 線存檔、通知設定。沒帶過去就會從零開始，學習規則也會失去目前的實戰紀錄。
- `research/data/`：研究用的歷史資料（約 160 MB），`./tests/test_all.sh` 對帳需要。

複製前先停掉 MacBook 上的伺服器，才不會複製到寫到一半的檔案：
```
pkill -f "invest_gs/.venv/bin/uvicorn"
```
`.venv/` 不用複製，安裝時會重建。

## 2. 在 Mac mini 安裝
```
curl -LsSf https://astral.sh/uv/install.sh | sh   # 沒有 uv 才需要，裝完重開終端機
cd invest_gs
./install.sh          # 只有 Mac mini 自己能開網頁
./install.sh lan      # 或：家裡其他裝置也能開，會要你設網頁密碼
```
安裝會建立 Python 環境、跑自我檢查，並設定成登入後自動啟動、當掉自動重開、運作時不睡眠。

「個股分析 → 財報與討論」的聊天是用 Mac mini 上的 Claude Code 回答，所以 Mac mini 也要裝好並登入一次：
```
curl -fsSL https://claude.ai/install.sh | bash
claude        # 第一次執行會要你登入 Claude 帳號，登入後輸入 /exit 離開
```
聊天紀錄（`data/ai_chat/`）可以一起帶過去，但對話的記憶留在 MacBook 上，換電腦後每檔股票會自動開新對話。

每天 21:00 的「復盤」說明段落也用這個 Claude Code；額度不夠時會先跳過，之後每小時再試，最多 3 次。

「成長股報告」也是用這個 Claude Code。專案裡有 `growth-stock-analyzer` 時，`./install.sh` 會把它連結到 `~/.claude/skills/`（只有一份）。報告存在 `data/ai_chat/report/`，跟著 `data/` 一起搬；SEC 財報快取 `data/sec/` 每天會重抓，不搬也可以。

## 3. Mac mini 的系統設定（不設的話晚上可能停擺）
- 系統設定 → 能源：開啟「停電後自動開機」、「顯示器關閉時防止自動進入睡眠」。
- 系統設定 → 使用者與群組：開啟自動登入（自動啟動是登入後才跑）。有開 FileVault 的話無法自動登入，停電重開後要手動登入一次。

## 4. 回到 MacBook（避免重複通知）
- 打開 MacBook 上的 Ora Probata →「通知設定」→ 把 ntfy 頻道清空、關掉 Mac 通知。
- 之後 MacBook 只拿來開發，或乾脆不開伺服器。兩台同時推播會重複通知，模擬帳戶也會各自交易。

## 5. 確認運作正常
- 打開網頁的「即時雷達」：上方要顯示「掃描中」和「即時 N/N」。
- 隔天的「早安摘要」如果寫了「雷達離線約 X 分」，代表晚上有睡眠或重開機，回頭檢查第 3 步。
- 本地 21:00 之後打開「復盤」：要看到當天的紀錄（當天有計畫進出、帳戶成交或規則動作時才會有）。
- 想做完整對帳（約 5–10 分鐘）：`./tests/test_all.sh`，最後要顯示「全部通過」。

## 之後更新程式
把改過的檔案複製過去，然後 `./restart.sh`（會交給系統重啟，不會和自動重開衝突）。
伺服器紀錄在 `data/server.log`，超過 20 MB 會在重啟時自動換新檔。
