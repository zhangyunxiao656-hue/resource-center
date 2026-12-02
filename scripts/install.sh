#!/usr/bin/env bash
# 免费资源中心 - 远程安装脚本 (在腾讯云上跑, 由部署包里带过来)
# 用法: 先把部署包传到 /tmp/rp-bundle, 再跑:  bash /tmp/rp-bundle/install.sh
# 做的事 (幂等, 可重复跑):
#  1. scripts/、monitor/ALERTING.md、docs/RECOVERY.md 拷到位, 脚本加可执行权限
#  2. data/*.json 只在包里更新时才覆盖 (cp -u, 不覆盖服务器上每日核对改过的)
#  3. api/main.py + requirements.txt 更新, venv 里装 bcrypt, 重启后端
#  4. systemd 单元按模板重渲染 (Restart=always), daemon-reload, 重启后端
#  5. nginx 配置按模板重渲染 + http 级片段, nginx -t 通过后 reload
#  6. 装 crontab (监控 5 分钟、备份 03:30、核对 04:00、统计 04:05、爬取每周日 05:00)
#  7. 自检: 首页/sitemap/robots/key/data/health 本机 curl 全 200
# 不碰: data/forum.db、RP_ADMIN_TOKEN 的 override、/home/ubuntu 下其他目录.
set -euo pipefail
APP_ROOT="${APP_ROOT:-/home/ubuntu/resource-platform}"
BUNDLE="${BUNDLE:-/tmp/rp-bundle}"
echo "== 安装包: $BUNDLE -> $APP_ROOT =="

# 1. 脚本与文档
mkdir -p "$APP_ROOT/scripts" "$APP_ROOT/monitor" "$APP_ROOT/docs"
cp -a "$BUNDLE/scripts/." "$APP_ROOT/scripts/"
chmod +x "$APP_ROOT/scripts/"*.sh 2>/dev/null || true
chmod +x "$APP_ROOT/scripts/"*.py 2>/dev/null || true
[ -f "$BUNDLE/monitor/ALERTING.md" ] && cp -a "$BUNDLE/monitor/ALERTING.md" "$APP_ROOT/monitor/"
[ -f "$BUNDLE/docs/RECOVERY.md" ] && cp -a "$BUNDLE/docs/RECOVERY.md" "$APP_ROOT/docs/"
[ -f "$BUNDLE/README.md" ] && cp -a "$BUNDLE/README.md" "$APP_ROOT/README.md"
cp -a "$BUNDLE/deploy/." "$APP_ROOT/deploy/"

# 2. 数据 JSON: 只在包里更新时覆盖 (服务器上的每日核对可能改过状态, 不能反向覆盖)
for f in servers.json models.json tools.json tutorials.json forum_seed.json; do
  if [ -f "$BUNDLE/data/$f" ]; then
    cp -u "$BUNDLE/data/$f" "$APP_ROOT/data/$f" && echo "数据更新: $f" || echo "数据保留服务器版: $f"
  fi
done

# 3. 前端: web/ 全量同步 (前端是代码, 以包为准; 不含 forum.db)
if [ -d "$BUNDLE/web" ]; then
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete "$BUNDLE/web/" "$APP_ROOT/web/"
  else
    cp -a "$BUNDLE/web/." "$APP_ROOT/web/"
  fi
fi

# 4. 后端代码 + 依赖
cp -a "$BUNDLE/api/." "$APP_ROOT/api/"
"$APP_ROOT/venv/bin/pip" install -q -r "$APP_ROOT/api/requirements.txt"

# 5. systemd 单元 (模板渲染, Restart=always; RP_ADMIN_TOKEN 的 override 不动)
sed -e "s|__APP_ROOT__|$APP_ROOT|g" -e "s|__APP_USER__|ubuntu|g" \
  "$BUNDLE/deploy/resource-platform-api.service" \
  | sudo tee /etc/systemd/system/resource-platform-api.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable resource-platform-api
sudo systemctl restart resource-platform-api

# 6. nginx (站点模板渲染 + http 级片段)
sudo chmod o+x "$(dirname "$APP_ROOT")" "$APP_ROOT" 2>/dev/null || true
sudo chmod -R o+rX "$APP_ROOT/web" "$APP_ROOT/data" 2>/dev/null || true
sed -e "s|__APP_ROOT__|$APP_ROOT|g" "$BUNDLE/deploy/nginx.conf" \
  | sudo tee /etc/nginx/sites-available/resource-platform >/dev/null
sudo ln -sf /etc/nginx/sites-available/resource-platform /etc/nginx/sites-enabled/resource-platform
sudo rm -f /etc/nginx/sites-enabled/default
if [ -f "$BUNDLE/deploy/nginx-rp-http.conf" ]; then
  sudo cp -a "$BUNDLE/deploy/nginx-rp-http.conf" /etc/nginx/conf.d/resource-platform-http.conf
fi
sudo nginx -t
sudo systemctl reload nginx

# 7. crontab (先清掉旧的本站行, 再追加; 不动其他任务)
CRON_TMP="$(mktemp)"
crontab -l 2>/dev/null | grep -v "resource-platform" | grep -v "rp-bundle" > "$CRON_TMP" || true
cat >> "$CRON_TMP" <<'CRONEOF'
*/5 * * * * /home/ubuntu/resource-platform/scripts/monitor.sh >> /home/ubuntu/resource-platform/monitor/cron.log 2>&1 # resource-platform monitor
30 3 * * * /home/ubuntu/resource-platform/scripts/backup.sh >> /home/ubuntu/resource-platform/scripts/logs/cron-backup.log 2>&1 # resource-platform backup
0 4 * * * /usr/bin/python3 /home/ubuntu/resource-platform/scripts/daily_check.py >> /home/ubuntu/resource-platform/scripts/logs/cron-daily.log 2>&1 # resource-platform daily-check
5 4 * * * /home/ubuntu/resource-platform/scripts/stats.sh >> /home/ubuntu/resource-platform/monitor/cron.log 2>&1 # resource-platform stats
0 5 * * 0 /usr/bin/python3 /home/ubuntu/resource-platform/scripts/crawl.py >> /home/ubuntu/resource-platform/scripts/logs/cron-crawl.log 2>&1 # resource-platform crawl
CRONEOF
crontab "$CRON_TMP"
rm -f "$CRON_TMP"

# 8. 自检
sleep 2
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo "后端健康检查通过"
    break
  fi
  [ "$i" = "10" ] && { echo "后端未起来, 看日志: sudo journalctl -u resource-platform-api -n 100"; exit 1; }
  sleep 1
done
echo "--- 本机自检 ---"
for p in / /sitemap.xml /robots.txt /data/servers.json /data/models.json /data/tools.json /api/health /docs /openapi.json; do
  printf "%-40s " "$p"
  curl -s -o /dev/null -w "HTTP %{http_code}\n" --max-time 10 "http://127.0.0.1$p"
done
KEYFILE="$(ls "$APP_ROOT/web"/[0-9a-f]*.txt 2>/dev/null | head -1)"
if [ -n "$KEYFILE" ]; then
  printf "%-40s " "/$(basename "$KEYFILE")"
  curl -s -o /dev/null -w "HTTP %{http_code}\n" --max-time 10 "http://127.0.0.1/$(basename "$KEYFILE")"
fi
echo "--- 服务状态 ---"
sudo systemctl show resource-platform-api -p Restart --value
sudo systemctl is-active resource-platform-api
sudo systemctl is-enabled resource-platform-api
echo "--- crontab ---"
crontab -l | grep resource-platform
echo "安装完成."
