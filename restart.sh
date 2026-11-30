#!/bin/sh
# 重新啟動 Ora Probata（背景執行，紀錄寫到 data/server.log）。只會有一個在跑：舊的會先結束。
# 用 ./install.sh 裝成系統自動啟動的電腦（例如 Mac mini）上，交給 launchd 重啟，才不會和它的自動重開搶 data/server.lock。
cd "$(dirname "$0")" || exit 1
JOB="gui/$(id -u)/com.quantdesk.server"
PAT="$(pwd)/.venv/bin/uvicorn (ora_probata\.)?app:app"  # also matches a server started before the package move
if [ -f data/server.log ] && [ "$(wc -c < data/server.log)" -gt 20000000 ]; then
  mv data/server.log data/server.log.1  # keep one old log (~0.6 MB a day); the restarted server opens a fresh one
fi
if launchctl print "$JOB" >/dev/null 2>&1; then
  launchctl kickstart -k "$JOB"
else
  pkill -f "$PAT"
  i=0
  while pgrep -f "$PAT" >/dev/null && [ $i -lt 30 ]; do sleep 0.5; i=$((i + 1)); done
  nohup ./start.sh >> data/server.log 2>&1 &
fi
i=0
until curl -sf -o /dev/null "http://127.0.0.1:${PORT:-8811}/" || [ $i -ge 60 ]; do sleep 0.5; i=$((i + 1)); done
echo "running: $(pgrep -f "$PAT" | wc -l | tr -d ' ') process(es)"
