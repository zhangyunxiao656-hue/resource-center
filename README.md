# 免费资源中心

副标题: 免费云服务器 · 免费 AI · 免费工具 · 实测分享

面向中国用户, 全部自包含: 不引用任何外部 CDN, 字体 / JS / CSS 全部本地。
前端是纯 HTML / CSS / JS 单页 (无框架, 标签页切换); 论坛后端是 FastAPI + 标准库 sqlite3。

## 目录结构

```
resource-platform/
├── README.md
├── web/                    # 静态前端 (部署后由 nginx 直接 serving)
│   ├── index.html
│   ├── style.css
│   ├── app.js
│   └── data/               # 留空! 数据由另一位工人生产 data/*.json, 部署时放进包根 data/
├── api/
│   ├── main.py             # FastAPI 论坛后端 (sqlite3, 无 ORM)
│   └── requirements.txt    # fastapi + uvicorn
├── data/                   # 包根数据目录 (部署时放入, 不在仓库里编数据)
│   ├── servers.json
│   ├── models.json
│   ├── tools.json
│   ├── tutorials.json
│   └── forum_seed.json     # 仅后端建库时用; 库为空时自动写入种子帖
└── deploy/
    ├── nginx.conf                      # nginx 模板 (__APP_ROOT__ 占位符)
    ├── resource-platform-api.service   # systemd 模板 (__APP_ROOT__ / __APP_USER__ 占位符)
    └── deploy.sh                       # 一键部署脚本 (Ubuntu 24.04, ubuntu 用户)
```

## 数据格式

前端默认从 `/data/*.json` 读 (nginx 把 `/data/` 映射到包根 `data/`):

- `servers.json`: 数组 `{name, category, specs, free, card, status, link?, notes, updated}`
  - `category` ∈ 免费VPS、免费容器/托管、免费AI算力、免费Shell、抽奖/活动、其他
  - `status` ∈ 可用、名额已满、待审核、已停用、待核实
- `models.json`: 数组 `{name, provider, status, notes, link?, updated}`, `status` ∈ 在用、已下架
- `tools.json`: 数组 `{name, category, desc, link?, free, status, updated}`
- `tutorials.json`: 数组 `{title, platform, bv?, url?, desc, updated}`
  - 有 `url` 用 `url`, 否则有 `bv` 拼 `https://www.bilibili.com/video/<bv>/`
- `forum_seed.json` (仅后端建库用): 数组 `{category, title, author, content, replies:[{author, content}]}`
  - `category` 必须在 新人必看、免费云服务器、免费AI、免费工具、资源分享、求助问答 里

前端页面说明: 首页站长推荐取 `status=可用` 的前 4 条服务器; AI 模型按 在用 / 已下架 分组,
已下架单独放底部灰区; 论坛按 category 分组显示, 发帖/回帖走 `/api/threads`。

## 本地开发 / 测试

```bash
# 后端 (任选其一)
python3 -m venv /tmp/rp-venv && /tmp/rp-venv/bin/pip install -r api/requirements.txt
RP_DB=/tmp/rp-test-data/forum.db /tmp/rp-venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
# 注意: 从包根跑 uvicorn 时, 工作目录须是 api/ 的父目录, 或用 PYTHONPATH=api;
# 最稳的是 cd 到包根:  uvicorn api.main:app (包根下有 api/__init__? 没有, 见下)
```

实际启动方式 (本包实测通过): 在包根目录跑

```bash
cd resource-platform
RP_DB=/tmp/rp-test-data/forum.db venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000
```

> `api.main` 是包导入: 只要当前目录 (或 PYTHONPATH) 是包根, `api/` 即使没有
> `__init__.py` 也能以 namespace package 方式导入 (Python 3.3+)。
> 因此 systemd 单元的 WorkingDirectory 必须是包根 (`/home/ubuntu/resource-platform`),
> 不能是 `.../api`, 否则 uvicorn 报 `ModuleNotFoundError: No module named 'api'`。
> 模板已按此写好, 部署后以 `curl /api/health` 为准验证。

前端静态测试:

```bash
cd web && python3 -m http.server 8080
# 浏览器打开 http://127.0.0.1:8080/ ; /data/*.json 需先放进 web/data/ 或用 nginx 思路验证
# JS 语法检查: node --check web/app.js (有 node 时) 或 python 提取检查
```

## 日常运维 (2026-12-02 起)

脚本在 `scripts/`, 部署时由 `scripts/install.sh` 装到腾讯云并配好 crontab:

| 脚本 | 周期 | 做的事 |
|---|---|---|
| `scripts/monitor.sh` | 每 5 分钟 | 查首页 + `/api/health` (本机+公网), 失败记 `monitor/alerts.log` 并自愈重启 |
| `scripts/backup.sh` | 每天 03:30 | 打包 `data/*.json` + `forum.db` 到 `backups/`, 验包、留 14 天 |
| `scripts/daily_check.py` | 每天 04:00 | 核对每条资源官网 (两次失败才下线)、复查个人信息、清 90 天以上访问日志 |
| `scripts/stats.sh` | 每天 04:05 | nginx 日志统计 (请求量、独立 IP、状态码、TOP 路径/IP、AI 爬虫) 到 `monitor/stats-*.txt` |
| `scripts/crawl.py` | 每周日 05:00 | 抓公开榜单筛候选 (只出候选清单, 不自动上站, 上站须实测通过) |
| `scripts/pull_backup.sh` | 每天 (InstaBox 上跑) | 把最新备份 + `alerts.log` 拉到 InstaBox 异地保存, 验 sha256 |

- 告警上报: 见 `monitor/ALERTING.md`。
- 故障恢复: 见 `docs/RECOVERY.md` (服务挂了、数据丢了、整机迁移)。
- HTTPS: 裸 IP 拿不到公开证书, 有域名后按 `deploy/HTTPS-README.md` 三步启用。
- 论坛注册登录: 邮箱注册+验证码、用户名+密码登录 (bcrypt)、注册/登录/发帖 IP 全记库、
  管理后台 (`/api/admin/*`, 凭证为 `RP_ADMIN_TOKEN`) 可查用户/IP/访问与爬虫日志、可封禁。
  邮件发送需配 `RP_SMTP_*` 环境变量, 未配时由管理员核验邮箱 (见 `api/main.py` 头部注释)。
- 防渗透: 全部 SQL 参数化、发帖须登录、管理走 token、nginx 限流 + 安全响应头、
  `/docs` 与 `/openapi.json` 已关闭、API 只返回前端需要的字段。

## 怎么部署

在目标机 Ubuntu 24.04 上, 以 `ubuntu` 用户, 在**包根目录**里跑:

```bash
bash deploy/deploy.sh
```

脚本做的事 (幂等, 可重复跑):

1. `apt-get update` 并装 nginx、python3-venv (已装就跳过)
2. 把包复制到 `/home/ubuntu/resource-platform/` (web/、data/ 用 rsync 同步;
   已有的 `data/forum.db` 会先备份、同步后再恢复, 不丢帖子)
3. `python3 -m venv /home/ubuntu/resource-platform/venv` (已存在就复用),
   venv 里 `pip install -r api/requirements.txt`
4. 写 `/etc/nginx/sites-available/resource-platform` (deploy/nginx.conf 模板,
   `__APP_ROOT__` 替换为实际目录): 80 端口, `/` → web/ 静态文件,
   `/data/` → data/ 的 JSON (只读, 只允许 GET/HEAD), `/api/` 反代 127.0.0.1:8000;
   启用站点, `nginx -t` 通过后 reload
5. 装 systemd 单元 (deploy/resource-platform-api.service 模板):
   以 ubuntu 用户跑 venv 里的 uvicorn, WorkingDirectory 与 RP_DB 见模板,
   `RP_DB=/home/ubuntu/resource-platform/data/forum.db`;
   daemon-reload、enable、restart
6. 首跑建库: 后端启动时库为空就自动读 `data/forum_seed.json` 写种子帖,
   脚本不用另做; 启动后 `curl /api/health` 确认, 最后输出访问地址与检查命令

脚本不动 `/home/ubuntu/bt-venv`、`/home/ubuntu/workspace` 和任何正在跑的进程
(只 restart 本站自己的 `resource-platform-api` 服务与 reload nginx)。

自定义安装位置 / 用户:

```bash
APP_ROOT=/home/ubuntu/resource-platform APP_USER=ubuntu bash deploy/deploy.sh
```

## 怎么迁移

整个站点 = 静态文件 + 一个 SQLite 文件, 拷走就能换机器接着跑:

1. 旧机: 拷走 `/home/ubuntu/resource-platform/web/`、`/home/ubuntu/resource-platform/data/`
   (含 `forum.db` 与 `*.json`), 以及 `api/` (代码)
2. 新机: 按上面“怎么部署”跑一遍 `deploy.sh`, 再把旧的 `data/forum.db` 覆盖回去,
   `sudo systemctl restart resource-platform-api` 即可
3. 若只换域名 / 换端口, 改 nginx 站点文件后 `sudo nginx -t && sudo systemctl reload nginx`

一句话: **拷走 web/、data/、forum.db 就能换机器接着跑。**

## 论坛管理办法

- 分类 (写死在后端, 发帖时 category 必须在其中, 否则 400):
  新人必看、免费云服务器、免费AI、免费工具、资源分享、求助问答
- 发帖校验: title 3-80 字, author 1-20 字, content 1-5000 字;
  回帖校验: author 1-20 字, content 1-5000 字
- 限流: 同一 IP 10 分钟内最多发 5 次 (发帖+回帖合计), 超了返回 429
- 拒绝内容里含 `<script` 或 `javascript:` 的提交 (400, 大小写不敏感)
- 前端渲染用户内容一律用 `textContent` / `createElement`, 不用 `innerHTML` 插用户内容 (防 XSS)
- 删除接口 (需管理员):
  - `DELETE /api/threads/{id}`, `DELETE /api/replies/{id}`
  - 请求头 `X-Admin-Token` 必须等于环境变量 `RP_ADMIN_TOKEN`, 否则 403;
    **不设该变量时这两个接口直接 403 (删不了)**
  - 开启方法 (token 值由管理员自己定, 不要写进代码/仓库):
    ```bash
    sudo systemctl edit resource-platform-api
    # 加一行: Environment="RP_ADMIN_TOKEN=你自己定的长随机串"
    sudo systemctl restart resource-platform-api
    ```
  - 删除示例: `curl -X DELETE -H "X-Admin-Token: <token>" http://127.0.0.1:8000/api/threads/1`
- 健康检查: `GET /api/health` 返回 `{"ok": true}`
- 日常运维:
  ```bash
  sudo systemctl status resource-platform-api --no-pager
  sudo journalctl -u resource-platform-api -n 100 --no-pager
  sudo nginx -t && sudo systemctl reload nginx
  ```

## 部署时要注意的事

1. **先把 `data/*.json` 放进包根 `data/` 再跑 deploy.sh**, 否则前端各板块显示为空
   (前端对缺失的 JSON 只显示“加载失败”, 不会崩, 但页面是空的)。
2. **部署后先 `curl /api/health`**, 再打开首页点一遍论坛发帖, 确认后端真的在跑。
   若 health 不通, 先看 `sudo journalctl -u resource-platform-api -n 100`。
3. **service 模板的导入路径**: 单元 WorkingDirectory 已设为包根, `uvicorn api.main:app`
   才能找到包; 不要把它改回 `.../api`。部署后务必以 health 检查为准。
4. `RP_ADMIN_TOKEN` 不要写进代码、不要写进 nginx.conf / service 模板正文,
   只用 `systemctl edit` 加; 换 token 后要 restart 服务。
5. 80 端口若已被其他服务占用, nginx 会起不来; 先确认 `sudo ss -tlnp | grep :80`。
6. `data/forum.db` 是论坛的全部数据, 备份 / 迁移时别漏了它; deploy.sh 同步 data/
   时会备份并恢复它, 但手动拷包时不要只拷 `*.json`。
7. 前端 B站 / 小红书入口是搜索链接 (搜“烟雨江洲一叶秋” / 搜“春念晚秋”),
   不是直达主页, 因为没有给固定的主页 URL; 有固定主页地址后可把 index.html 里的
   两个链接换成直达链接。
