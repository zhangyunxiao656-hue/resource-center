# 免费资源中心 - 故障恢复步骤

服务器: 腾讯云轻量 (Ubuntu 24.04), 站点目录 `/home/ubuntu/resource-platform/`,
服务 `resource-platform-api` (systemd, Restart=always), nginx 80 端口。
备份: 本机每天 03:30 打包 (`backups/rp-YYYYMMDD-HHMM.tgz`, 保留 14 天),
异地每天拉一份到 InstaBox `/data/home/rp-backups/` (保留 14 天, 带 sha256)。

## 1. 后端挂了 (论坛 API 不通, 首页静态部分正常)

自动: systemd `Restart=always`, 进程退出 5 秒内自己拉起来;
监控脚本每 5 分钟查一次, 不通会再 restart 一次并记 `monitor/alerts.log`。

手动:

```bash
sudo systemctl status resource-platform-api --no-pager
sudo journalctl -u resource-platform-api -n 100 --no-pager
sudo systemctl restart resource-platform-api
curl -s http://127.0.0.1:8000/api/health   # 应返回 {"ok":true}
```

## 2. nginx 挂了 / 首页打不开

```bash
sudo nginx -t
sudo systemctl restart nginx
curl -s -o /dev/null -w "HTTP %{http_code}\n" http://127.0.0.1/
curl -s -o /dev/null -w "HTTP %{http_code}\n" http://129.204.38.174/
```

## 3. 数据丢了 / 数据文件坏了 (从备份恢复)

```bash
cd /home/ubuntu/resource-platform
# 停后端, 防止恢复一半时被写
sudo systemctl stop resource-platform-api
# 选最新的备份 (本机 backups/ 里没有就去 InstaBox /data/home/rp-backups/ 取)
ls -t backups/rp-*.tgz | head -3
# 先验包: 列内容 + 校验 JSON 与 forum.db
tar tzf backups/rp-<最新>.tgz
# 恢复 (只覆盖 data/ 下的 5 个 JSON + forum.db, 不动代码)
sudo tar xzf backups/rp-<最新>.tgz
sudo chown -R ubuntu:ubuntu data/
sudo systemctl start resource-platform-api
# 验证: 首页各板块 + 论坛帖子数
curl -s http://127.0.0.1/data/servers.json | head -c 200; echo
curl -s http://127.0.0.1:8000/api/threads | head -c 200; echo
curl -s http://127.0.0.1:8000/api/health
```

演练记录: 2026-12-02 已演练一次 (服务 kill 后自动重启 + 从备份恢复数据,
均验证通过, 详见当日工作报告)。

## 4. 数据库损坏 (forum.db 打不开)

```bash
# 先看能不能抢救: sqlite3 自带恢复
python3 -c "import sqlite3; print(sqlite3.connect('data/forum.db').execute('PRAGMA integrity_check').fetchone())"
# integrity_check 不是 ok 就直接走第 3 条从备份恢复, 不要手工修库。
```

## 5. 整台机器没了 (迁移)

站点 = 静态文件 + 一个 SQLite 文件, 拷走就能跑:

```bash
# 旧机 (或从 InstaBox 的异地备份包里解出 data/):
#   web/、data/ (含 forum.db 与 *.json)、api/、deploy/
# 新机 (Ubuntu 24.04): 把包根放好后跑
bash deploy/deploy.sh
# 再把旧的 data/forum.db 覆盖回去, 重启后端:
sudo systemctl restart resource-platform-api
curl -s http://127.0.0.1:8000/api/health
```

注意: `deploy.sh` 同步 `data/` 时用 `--update` (只覆盖包里更新的文件),
不会把服务器上每日核对改过的状态反向覆盖掉; 但迁移时请先确认包里的
`data/*.json` 是最新的, 否则先从备份里恢复 (第 3 条)。

## 6. 管理员 token 相关

- token 只存在 `/etc/systemd/system/resource-platform-api.service.d/override.conf`
  (Environment 行), 不要写进代码、仓库或聊天。
- 验证 token 能用: 无 token / 错 token 调删除应返回 403; 对的 token 才能删。
- 换 token: `sudo systemctl edit resource-platform-api` 改值后
  `sudo systemctl restart resource-platform-api`。**不要重设、不要外泄。**
- 论坛用户密码是 bcrypt 哈希, 忘密码只能由用户走"重置" (待接 SMTP 后);
  管理员不能反查密码, 只能封禁/解封/核验邮箱。
