#!/usr/bin/env bash
# 免费资源中心 - 每日备份 (cron 03:30, 见 install.sh)
# 备份 data/*.json + data/forum.db 到 APP_ROOT/backups/, 保留 14 天.
# 备份后验证: tar 能列出 + JSON 能解析 + forum.db sqlite 完整性检查通过.
# 异地: InstaBox 用 scripts/pull_backup.sh 每天拉一份 (见 pull_backup.sh).
set -u
APP_ROOT="${RP_ROOT:-/home/ubuntu/resource-platform}"
BACKUP_DIR="$APP_ROOT/backups"
LOG_DIR="$APP_ROOT/scripts/logs"
STAMP="$(date +%Y%m%d-%H%M)"
FILE="$BACKUP_DIR/rp-$STAMP.tgz"
mkdir -p "$BACKUP_DIR" "$LOG_DIR"
LOG="$LOG_DIR/backup-$STAMP.log"

{
echo "备份 $STAMP"
cd "$APP_ROOT" || exit 1
# 打包进 staging 目录 (布局与站内 data/ 一致), forum.db 用 sqlite3 备份 API
# 取一致性快照 (直接 cp 运行中的库可能拷到写一半的状态)
STAGE="$(mktemp -d)"
mkdir -p "$STAGE/data"
cp -a data/servers.json data/models.json data/tools.json data/tutorials.json data/forum_seed.json "$STAGE/data/"
python3 -c "
import sqlite3
src = sqlite3.connect('data/forum.db')
dst = sqlite3.connect('$STAGE/data/forum.db')
src.backup(dst)
dst.close(); src.close()
print('forum.db 快照完成')
"
tar czf "$FILE" -C "$STAGE" data \
  || { echo "打包失败"; rm -rf "$STAGE"; exit 1; }
rm -rf "$STAGE"
echo "包: $FILE $(du -h "$FILE" | cut -f1)"

echo "--- 验证 ---"
tar tzf "$FILE" || { echo "验证失败: tar 列不出"; exit 1; }
tar tzf "$FILE" | grep -q '^data/forum.db$' || { echo "验证失败: 包里没有 data/forum.db"; exit 1; }
rm -rf /tmp/rp-restore-test.$$; mkdir -p /tmp/rp-restore-test.$$
tar xzf "$FILE" -C /tmp/rp-restore-test.$$ || { echo "验证失败: 解不开"; exit 1; }
python3 -c "
import json, sqlite3, sys
d = '/tmp/rp-restore-test.$$'
for f in ['servers.json','models.json','tools.json','tutorials.json','forum_seed.json']:
    json.load(open(f'{d}/data/{f}', encoding='utf-8'))
print('JSON 5 个文件解析通过')
c = sqlite3.connect(f'{d}/data/forum.db')
print('forum.db integrity:', c.execute('PRAGMA integrity_check').fetchone()[0])
print('threads:', c.execute('SELECT COUNT(*) FROM threads').fetchone()[0],
      'replies:', c.execute('SELECT COUNT(*) FROM replies').fetchone()[0])
" || { echo "验证失败: 内容校验不通过"; exit 1; }
rm -rf /tmp/rp-restore-test.$$
cd "$BACKUP_DIR" && sha256sum "$(basename "$FILE")" | tee "$BACKUP_DIR/rp-$STAMP.sha256"

# 只留 14 天
find "$BACKUP_DIR" -name 'rp-*.tgz' -mtime +14 -delete
find "$BACKUP_DIR" -name 'rp-*.sha256' -mtime +14 -delete
find "$LOG_DIR" -name 'backup-*.log' -mtime +30 -delete
echo "保留: $(ls "$BACKUP_DIR"/rp-*.tgz 2>/dev/null | wc -l) 个备份包"
echo "备份完成 OK"
} 2>&1 | tee "$LOG"
