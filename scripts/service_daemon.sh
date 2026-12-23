#!/usr/bin/env bash
# 8899 服务守护（2026-12-21）：进程被杀 / 平台冷启后自动拉起；
# 每小时自检一次线上可用性并记入 data/service_daemon.log。
# 由 supervisord 托管（见 scripts/service_daemon.py），不再用裸 nohup。
set -u
ROOT=/workspace/tick-stock-panel
URL=${TICK_SITE_URL:-https://ab1dde4ffb5e275c5.app.workbuddy.host/}
# 在线应用若启用了 sharecode 访问控制，完整地址（含 ?sharecode=...）放 data/site_url（不入库）
[ -s "$ROOT/data/site_url" ] && URL="$(tr -d '\r\n' < "$ROOT/data/site_url")"
LOG="$ROOT/data/service_daemon.log"
PY=/root/.pyenv/versions/3.11.1/bin/python
mkdir -p "$ROOT/data"
log() { echo "[$(date '+%F %T')] $*" >> "$LOG"; }

running() { ss -ltn 2>/dev/null | grep -q ':8899 '; }

start_srv() {
  cd "$ROOT/server" || return
  setsid nohup "$PY" run.py >> /tmp/niucap_8899.log 2>&1 < /dev/null &
  log "检测到 8899 掉线，已拉起 run.py (pid $!)"
  # 等它起来（冷启约 25~30s，最多等 90s）
  local i=0
  while [ $i -lt 60 ]; do sleep 1.5; running && return 0; i=$((i+1)); done
  log "拉起后 90s 仍不在 8899 监听（需人工排查）"
}

check_online() {
  local out err
  out=$(timeout 90 "$PY" "$ROOT/scripts/health_check.py" --url "$URL" --json 2>/dev/null) || true
  err=$(echo "$out" | "$PY" -c 'import sys,json
try:
 d=json.load(sys.stdin); r=d.get("result",{}); print("; ".join(r.get("failed") or []) or "探测超时/无输出")
except Exception: print("探测超时/无输出")' 2>/dev/null)
  if echo "$out" | grep -q '"healthy": true'; then
    log "巡检 在线 ✅ ($URL)"
  elif echo "$err" | grep -q "行情已加载"; then
    # 冷启动窗口行情缓存还没就绪（market_count=0），不算掉线
    log "巡检 在线（冷启动中，行情缓存未就绪）⚠️ ($URL) — $err"
  else
    log "巡检 掉线 ❌ ($URL) — $err"
  fi
}

running || start_srv
log "守护启动（supervisor 托管）：监听 :8899，每整点巡检一次，掉线后 15s 内自愈"
LAST_HOUR=""
while true; do
  running || start_srv
  # 整点触发一次线上巡检（用小时标记去重，避免同小时内重复）
  H="$(date +%H)"; if [ "$H" != "$LAST_HOUR" ]; then LAST_HOUR="$H"; check_online; fi
  sleep 5
done
