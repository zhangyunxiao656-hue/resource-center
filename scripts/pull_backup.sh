#!/usr/bin/env bash
# 免费资源中心 - 异地拉备份 (在 InstaBox 上跑, 由云端 cron/人工触发)
# 从腾讯云把最新备份包 + 告警日志拉到 InstaBox /data/home/rp-backups/,
# 校验 sha256, 保留 14 天. 在 InstaBox 上这样跑:
#   bash pull_backup.sh
# (本机直连腾讯云 22 端口被出口代理挡住, 所以拉备份走 InstaBox 的美国出口.)
set -u
KEY="/data/home/.ssh/id_ed25519"
HOST="ubuntu@129.204.38.174"
REMOTE_DIR="/home/ubuntu/resource-platform/backups"
MON_DIR="/home/ubuntu/resource-platform/monitor"
LOCAL_DIR="/data/home/rp-backups"
mkdir -p "$LOCAL_DIR"

LATEST="$(ssh -i "$KEY" -o BatchMode=yes -o ConnectTimeout=15 "$HOST" \
  'ls -t /home/ubuntu/resource-platform/backups/rp-*.tgz 2>/dev/null | head -1')"
if [ -z "$LATEST" ]; then echo "腾讯云上没有备份包"; exit 1; fi
BASE="$(basename "$LATEST")"
echo "最新备份: $BASE"
scp -i "$KEY" -o BatchMode=yes -o ConnectTimeout=30 "$HOST:$LATEST" "$LOCAL_DIR/$BASE" \
  || { echo "scp 备份包失败"; exit 1; }
# 注意: 备份脚本写的是 rp-<时间戳>.sha256 (不是 .tgz.sha256)
SHAFILE="${LATEST%.tgz}.sha256"
scp -i "$KEY" -o BatchMode=yes -o ConnectTimeout=30 "$HOST:$SHAFILE" "$LOCAL_DIR/$BASE.sha256" 2>/dev/null || true
scp -i "$KEY" -o BatchMode=yes -o ConnectTimeout=30 "$HOST:$MON_DIR/alerts.log" "$LOCAL_DIR/alerts.log" 2>/dev/null || true
scp -i "$KEY" -o BatchMode=yes -o ConnectTimeout=30 "$HOST:$MON_DIR/last_check.json" "$LOCAL_DIR/last_check.json" 2>/dev/null || true
cd "$LOCAL_DIR" || exit 1
if [ -f "$BASE.sha256" ]; then
  # sidecar 里可能是绝对路径, 只取文件名再校验 (在备份目录内)
  sed 's|.*/||' "$BASE.sha256" | sha256sum -c - || { echo "sha256 校验失败"; exit 1; }
  echo "sha256 校验通过"
else
  echo "无 sha256 文件, 跳过校验 (包已拉回, 大小 $(du -h "$BASE" | cut -f1))"
fi
tar tzf "$BASE" >/dev/null || { echo "包打不开"; exit 1; }
echo "包内容校验通过:"
tar tzf "$BASE"
find "$LOCAL_DIR" -name 'rp-*.tgz' -mtime +14 -delete
find "$LOCAL_DIR" -name 'rp-*.sha256' -mtime +14 -delete
echo "异地备份完成: $LOCAL_DIR/$BASE (保留 $(ls "$LOCAL_DIR"/rp-*.tgz 2>/dev/null | wc -l) 个)"
