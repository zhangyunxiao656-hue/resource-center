#!/usr/bin/env bash
# 免费资源中心 - 一键部署脚本
# 在目标机 Ubuntu 24.04 上以 ubuntu 用户跑, 用 sudo 装系统包.
# 用法: 在包根目录里跑:  bash deploy/deploy.sh
#   (脚本所在目录的上一级就是包根目录)
# 幂等: 重复跑不会破坏已有数据; 不动 /home/ubuntu/bt-venv、
# /home/ubuntu/workspace 和任何正在跑的进程 (只 restart 本站自己的服务).
set -euo pipefail

APP_USER="${APP_USER:-ubuntu}"
APP_ROOT="${APP_ROOT:-/home/ubuntu/resource-platform}"
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

echo "== 免费资源中心部署 =="
echo "包来源: $SRC_DIR"
echo "部署到: $APP_ROOT (用户 $APP_USER)"

# 1. 系统包 (已装就跳过)
echo "[1/6] 安装系统包 nginx / python3-venv ..."
if ! dpkg -s nginx >/dev/null 2>&1 || ! dpkg -s python3-venv >/dev/null 2>&1; then
  sudo apt-get update
  sudo apt-get install -y nginx python3-venv
else
  echo "nginx 与 python3-venv 已安装, 跳过。"
fi

# 2. 复制代码包 (只覆盖本站目录; 用 /. 写法拷内容, 重跑不嵌套)
#    若脚本就在部署目录里跑 (源与目标相同), 文件已在位, 跳过复制。
echo "[2/6] 复制代码到 $APP_ROOT ..."
if [ "$SRC_DIR" = "$APP_ROOT" ]; then
  echo "源目录与部署目录相同, 文件已在位, 跳过复制。"
else
  mkdir -p "$APP_ROOT" "$APP_ROOT/api" "$APP_ROOT/deploy"
  cp -a "$SRC_DIR/api/." "$APP_ROOT/api/"
  cp -a "$SRC_DIR/deploy/." "$APP_ROOT/deploy/"
  cp -a "$SRC_DIR/README.md" "$APP_ROOT/" 2>/dev/null || true
  mkdir -p "$APP_ROOT/web" "$APP_ROOT/data"
  # web/ 与 data/ 用 rsync 同步 (有 rsync 就用, 没有就 cp; 同步会删目标里多余的旧文件,
  # 但 forum.db 不在 web/ 或 data/ 的同步源里, 不会被删 -- 注意: data/ 同步源若含 forum.db
  # 也不覆盖? 见下: 先备份 forum.db, 同步后再恢复, 保证种子/旧帖不丢)
  if [ -f "$APP_ROOT/data/forum.db" ]; then
    cp -a "$APP_ROOT/data/forum.db" /tmp/forum.db.bak
    DB_BACKED_UP=1
  else
    DB_BACKED_UP=0
  fi
  if command -v rsync >/dev/null 2>&1; then
    rsync -a --delete "$SRC_DIR/web/" "$APP_ROOT/web/"
    # data/ 不用 --delete、只同步更新的文件: 服务器上的每日核对脚本会改状态,
    # 全量覆盖会把核对结果反向覆盖掉 (见 scripts/daily_check.py)
    rsync -a --update "$SRC_DIR/data/" "$APP_ROOT/data/"
  else
    cp -a "$SRC_DIR/web/." "$APP_ROOT/web/"
    cp -au "$SRC_DIR/data/." "$APP_ROOT/data/"
  fi
  if [ "$DB_BACKED_UP" = "1" ]; then
    cp -a /tmp/forum.db.bak "$APP_ROOT/data/forum.db"
    rm -f /tmp/forum.db.bak
  fi
fi

# 3. venv (已存在就复用)
echo "[3/6] 准备 venv ..."
if [ ! -x "$APP_ROOT/venv/bin/python" ]; then
  python3 -m venv "$APP_ROOT/venv"
fi
"$APP_ROOT/venv/bin/pip" install -q --upgrade pip
"$APP_ROOT/venv/bin/pip" install -q -r "$APP_ROOT/api/requirements.txt"

# 4. nginx (模板替换占位符, 不写死 IP)
echo "[4/6] 配置 nginx ..."
# nginx 以 www-data 跑, 目录默认 770 会挡住它: 给路径加 o+x、web/ 与 data/ 加 o+rX
sudo chmod o+x "$(dirname "$APP_ROOT")" "$APP_ROOT" 2>/dev/null || true
sudo chmod -R o+rX "$APP_ROOT/web" "$APP_ROOT/data" 2>/dev/null || true
sed -e "s|__APP_ROOT__|$APP_ROOT|g" "$SRC_DIR/deploy/nginx.conf" \
  | sudo tee /etc/nginx/sites-available/resource-platform >/dev/null
sudo ln -sf /etc/nginx/sites-available/resource-platform /etc/nginx/sites-enabled/resource-platform
# 停掉 Ubuntu 自带的 default 站点, 否则它会抢占 80 端口的默认 server (server_name _ 相同, 按字母序 default 在先)
sudo rm -f /etc/nginx/sites-enabled/default
# http 级片段 (gzip 类型、server_tokens、限流 zone)
sudo cp -a "$SRC_DIR/deploy/nginx-rp-http.conf" /etc/nginx/conf.d/resource-platform-http.conf
sudo nginx -t
sudo systemctl reload nginx

# 5. systemd 单元 (模板替换占位符)
echo "[5/6] 配置 systemd ..."
sed -e "s|__APP_ROOT__|$APP_ROOT|g" -e "s|__APP_USER__|$APP_USER|g" \
  "$SRC_DIR/deploy/resource-platform-api.service" \
  | sudo tee /etc/systemd/system/resource-platform-api.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable resource-platform-api
sudo systemctl restart resource-platform-api

# 6. 首跑检查
echo "[6/6] 检查后端 ..."
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -fsS http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo "后端健康检查通过: /api/health 返回 ok"
    break
  fi
  if [ "$i" = "10" ]; then
    echo "警告: 后端 10 次重试后仍未响应, 请看日志: sudo journalctl -u resource-platform-api -n 100"
    exit 1
  fi
  sleep 1
done
# 种子帖由后端启动时自动写入, 不用脚本另做.

# 访问地址: 优先取本机公网 IP, 取不到就用内网 IP
PUBLIC_IP="$(curl -fsS --max-time 5 https://ifconfig.me 2>/dev/null || hostname -I | awk '{print $1}')"
echo ""
echo "部署完成."
echo "访问地址: http://${PUBLIC_IP}/"
echo "检查命令:"
echo "  curl http://${PUBLIC_IP}/api/health"
echo "  curl http://${PUBLIC_IP}/data/servers.json | head -c 500"
echo "  sudo systemctl status resource-platform-api --no-pager"
echo "  sudo journalctl -u resource-platform-api -n 50 --no-pager"
echo "  sudo nginx -t"
