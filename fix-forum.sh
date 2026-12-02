#!/usr/bin/env bash
# Reset forum.db (threads table) if it holds only the 4 seed threads, then restart.
set -euo pipefail
APP=/home/ubuntu/resource-platform
echo "== check threads =="
python3 - <<'PY'
import sqlite3, os
db = "/home/ubuntu/resource-platform/data/forum.db"
seed_titles = {
    "新人必看：免费云服务器怎么选（免卡路线汇总）",
    "免费 AI 模型实测交流：你用过哪个免费模型",
    "资源分享：你发现的好用免费工具",
    "求助：HelioHost 抢名额有什么技巧",
}
if not os.path.exists(db):
    print("NO forum.db - will seed fresh on restart")
else:
    c = sqlite3.connect(db)
    rows = list(c.execute("SELECT id, title FROM threads"))
    print("THREADS:", len(rows))
    for tid, title in rows:
        print(" -", tid, title)
    titles = {t for _, t in rows}
    if titles <= seed_titles and len(rows) <= 4:
        print("ONLY SEED THREADS - resetting forum.db")
        os.remove(db)
        print("forum.db removed")
    else:
        print("HAS NON-SEED THREADS - NOT deleting forum.db")
PY
echo "== restart services =="
sudo systemctl restart resource-platform-api
sudo systemctl reload nginx
sleep 3
echo "== verify =="
curl -s http://127.0.0.1/api/health; echo
curl -s http://127.0.0.1/api/threads | head -c 1500; echo
curl -s http://127.0.0.1/data/servers.json | head -c 300; echo
echo "DONE"
