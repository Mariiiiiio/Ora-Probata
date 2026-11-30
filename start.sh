#!/bin/sh
# 啟動 Ora Probata。預設只有這台電腦能連：http://127.0.0.1:8811
# 開放給家裡網路的其他裝置：HOST=0.0.0.0 QD_PASSWORD=網頁密碼 ./start.sh
cd "$(dirname "$0")" || exit 1
if [ "${HOST:-127.0.0.1}" != "127.0.0.1" ] && [ -z "$QD_PASSWORD" ]; then
  echo "開放到網路時一定要設定 QD_PASSWORD（網頁密碼）" >&2
  exit 1
fi
exec .venv/bin/uvicorn ora_probata.app:app --host "${HOST:-127.0.0.1}" --port "${PORT:-8811}" --no-access-log --timeout-graceful-shutdown 5
