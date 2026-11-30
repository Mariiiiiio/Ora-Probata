#!/bin/sh
# 在新的 Mac（例如 Mac mini）安裝 Ora Probata：建立 Python 環境、跑自我檢查，
# 再設定成登入後自動啟動、當掉自動重開、運作期間電腦不睡眠。重複執行也沒關係。
#   ./install.sh       只有這台電腦能打開網頁
#   ./install.sh lan   家裡網路的其他裝置（MacBook、手機）也能打開，需要設定網頁密碼
set -e
cd "$(dirname "$0")"
DIR=$(pwd)

command -v uv >/dev/null 2>&1 || {
  echo "需要先安裝 uv（Python 套件管理工具）："
  echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "裝好後重開終端機，再執行一次 ./install.sh"
  exit 1
}

ENV=""
if [ "$1" = "lan" ]; then
  printf "設定網頁密碼（其他裝置連線時要輸入，不要用重要的密碼）："
  trap 'stty echo 2>/dev/null' EXIT INT
  stty -echo; read -r PW; stty echo; echo
  [ -n "$PW" ] || { echo "密碼不能是空的"; exit 1; }
  PW=$(printf '%s' "$PW" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g')
  IP=$(ipconfig getifaddr en0 || ipconfig getifaddr en1 || echo "")
  URL="http://$(scutil --get LocalHostName).local:8811/#radar"
  ENV="<key>EnvironmentVariables</key><dict><key>HOST</key><string>0.0.0.0</string><key>QD_PASSWORD</key><string>$PW</string><key>QD_URL</key><string>$URL</string></dict>"
fi

# requirements.txt installs gs-quant from ./gs-quant, which is not in this repo
[ -d gs-quant ] || git clone --depth 1 --branch release-2.2.1 https://github.com/goldmansachs/gs-quant.git gs-quant

echo "1/3 建立 Python 環境（第一次約需幾分鐘）"
uv venv --clear --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt

if [ -f tests/test_app.py ]; then  # the public copy ships without tests/
  echo "2/3 自我檢查"
  .venv/bin/python tests/test_app.py
fi

SK="$HOME/.claude/skills/growth-stock-analyzer"  # the skill has one copy, in this folder; Claude Code gets a link to it
mkdir -p "$HOME/.claude/skills"
if [ ! -d growth-stock-analyzer ]; then :  # the growth report framework is not distributed: bring your own (README)
elif [ -d "$SK" ] && [ ! -L "$SK" ]; then echo "（$SK 是一般資料夾，保留原樣）"; else ln -sfn "$DIR/growth-stock-analyzer" "$SK"; fi

echo "3/3 設定自動啟動"
mkdir -p data "$HOME/Library/LaunchAgents"
PLIST="$HOME/Library/LaunchAgents/com.quantdesk.server.plist"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.quantdesk.server</string>
  <key>ProgramArguments</key>
  <array><string>/usr/bin/caffeinate</string><string>-is</string><string>$DIR/start.sh</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  $ENV
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$DIR/data/server.log</string>
  <key>StandardErrorPath</key><string>$DIR/data/server.log</string>
</dict>
</plist>
EOF
chmod 600 "$PLIST"  # holds the web password in LAN mode
launchctl bootout "gui/$(id -u)/com.quantdesk.server" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo "完成：Ora Probata 已在背景執行。"
if [ -n "$ENV" ]; then
  echo "家裡網路的裝置打開：http://${IP:-這台的IP}:8811 或 http://$(scutil --get LocalHostName).local:8811"
  echo "登入時帳號隨便填，密碼是剛剛設定的那組。"
else
  echo "在這台打開：http://127.0.0.1:8811"
fi
echo "停止：launchctl bootout gui/$(id -u)/com.quantdesk.server"
echo "重新啟動：./restart.sh（會交給系統重啟，不會和自動重開衝突）"
echo "提醒：如果另一台電腦（例如開發用的 MacBook）也在跑 Ora Probata，請在那台的「通知設定」把 ntfy 頻道清空，"
echo "      否則兩台會各推一次通知，模擬帳戶也會各自交易。"
