#!/usr/bin/env bash
# Redeploy cleaned resource-platform data on Tencent Cloud.
# 1. Extract cleaned data tarball into the app dir.
# 2. Reset forum.db ONLY if it contains just the 4 seed posts (safe to re-seed);
#    otherwise leave it and report.
# 3. Restart the API service and reload nginx.
set -euo pipefail
APP=/home/ubuntu/resource-platform
echo "== extract cleaned data =="
tar xzf /tmp/rp-data-clean.tar.gz -C "$APP"
ls -la "$APP/data/"
echo "== check forum.db =="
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
    posts = list(c.execute("SELECT id, title FROM posts"))
    print("POSTS:", len(posts))
    for pid, title in posts:
        print(" -", pid, title)
    titles = {t for _, t in posts}
    if titles <= seed_titles and len(posts) <= 4:
        print("ONLY SEED POSTS - resetting forum.db")
        os.remove(db)
        print("forum.db removed")
    else:
        print("HAS NON-SEED POSTS - NOT deleting forum.db; seed posts need manual update")
PY
echo "== restart services =="
sudo systemctl restart resource-platform-api
sudo systemctl reload nginx
sleep 3
echo "== verify =="
curl -s http://127.0.0.1/api/health; echo
curl -s http://127.0.0.1/data/servers.json | head -c 400; echo
echo "DONE"
