#!/usr/bin/env bash
# 免费资源中心 - 健康监控 (cron 每 5 分钟, 见 install.sh)
# 查首页 + /api/health (本机 + 公网 IP 两路); 失败记告警并尝试自愈:
#   API 挂了 -> systemctl restart resource-platform-api, 5 秒后复查
#   首页挂了但 API 正常 -> nginx reload, 不行则 restart nginx
# 每次结果写 monitor/last_check.json; 失败/恢复记 monitor/alerts.log.
# 告警上报: 见 monitor/ALERTING.md (备份拉取时把 alerts.log 带到 InstaBox, 由早简报汇总).
set -u
APP_ROOT="${RP_ROOT:-/home/ubuntu/resource-platform}"
MON_DIR="$APP_ROOT/monitor"
mkdir -p "$MON_DIR"
NOW="$(date '+%Y-%m-%d %H:%M:%S %Z')"
STAMP="$(date +%s)"

check() { # $1=url -> 打印 HTTP 码, 失败打印 000
  curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$1" 2>/dev/null || echo 000
}

HOME_LOCAL="$(check http://127.0.0.1/)"
API_LOCAL="$(check http://127.0.0.1:8000/api/health)"
HOME_PUB="$(check http://129.204.38.174/)"

STATUS="ok"
ACTIONS=""
if [ "$API_LOCAL" != "200" ]; then
  STATUS="api-down"
  ACTIONS="restart-api"
  echo "[$NOW] ALERT api-down api_health=$API_LOCAL home_local=$HOME_LOCAL home_pub=$HOME_PUB -> restart resource-platform-api" >> "$MON_DIR/alerts.log"
  sudo -n systemctl restart resource-platform-api 2>>"$MON_DIR/alerts.log" || echo "[$NOW] restart api 需要 sudo, 失败" >> "$MON_DIR/alerts.log"
  sleep 5
  API_LOCAL="$(check http://127.0.0.1:8000/api/health)"
  if [ "$API_LOCAL" = "200" ]; then
    echo "[$NOW] RECOVERED api 恢复 (restart 后 health=200)" >> "$MON_DIR/alerts.log"
    STATUS="recovered-api"
  else
    echo "[$NOW] STILL-DOWN api 重启后仍不通 api_health=$API_LOCAL" >> "$MON_DIR/alerts.log"
  fi
fi
if [ "$HOME_LOCAL" != "200" ] || [ "$HOME_PUB" != "200" ]; then
  if [ "$STATUS" = "ok" ]; then STATUS="web-down"; else STATUS="$STATUS+web-down"; fi
  ACTIONS="$ACTIONS reload-nginx"
  echo "[$NOW] ALERT web-down home_local=$HOME_LOCAL home_pub=$HOME_PUB api=$API_LOCAL -> nginx reload" >> "$MON_DIR/alerts.log"
  sudo -n systemctl reload nginx 2>>"$MON_DIR/alerts.log" || sudo -n systemctl restart nginx 2>>"$MON_DIR/alerts.log" || echo "[$NOW] nginx reload/restart 失败" >> "$MON_DIR/alerts.log"
  sleep 2
  HOME_LOCAL="$(check http://127.0.0.1/)"
  HOME_PUB="$(check http://129.204.38.174/)"
  if [ "$HOME_LOCAL" = "200" ] && [ "$HOME_PUB" = "200" ]; then
    echo "[$NOW] RECOVERED web 恢复 (nginx reload 后首页 200)" >> "$MON_DIR/alerts.log"
    STATUS="recovered-web"
  else
    echo "[$NOW] STILL-DOWN web 重载后仍不通 home_local=$HOME_LOCAL home_pub=$HOME_PUB" >> "$MON_DIR/alerts.log"
  fi
fi

printf '{"time":"%s","epoch":%s,"status":"%s","home_local":"%s","api_local":"%s","home_pub":"%s","actions":"%s"}\n' \
  "$NOW" "$STAMP" "$STATUS" "$HOME_LOCAL" "$API_LOCAL" "$HOME_PUB" "$ACTIONS" > "$MON_DIR/last_check.json"
# 告警日志瘦身: 只留 30 天
find "$MON_DIR" -name 'alerts.log' -mtime +30 -exec sh -c 'tail -500 "$1" > "$1.tmp" && mv "$1.tmp" "$1"' _ {} \; 2>/dev/null
[ "$STATUS" = "ok" ] || echo "[$NOW] status=$STATUS home=$HOME_LOCAL/$HOME_PUB api=$API_LOCAL actions=$ACTIONS"
exit 0
