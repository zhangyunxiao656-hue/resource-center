# 免费资源中心迁移手册（三候选）

> 生成时间：2026-12-02 12:30–12:35 CST。只做核查与手册，**不迁移、不改 DNS、不碰线上站、不新建定时任务、不注册账号**。
> 线上站现状：腾讯云轻量 http://129.204.38.174/（nginx + FastAPI + SQLite，磁盘 33MB、内存约 50MB），2026-12-31 16:19 到期，12-28 到期检查前必须定好新去处；腾讯云在新家稳定前一直留着，不提前下线。
> 评估原文：`~/workspace/resource-platform/migration-assessment-2026-12-02.md`（六条标准与对比表）；恢复步骤原文：`~/workspace/resource-platform/docs/RECOVERY.md`。

## 0. 本次复查结果（2026-12-02 12:30–12:32 CST）

| 线 | 查了什么 | 查到什么 | 结论 |
|---|---|---|---|
| Oracle Arm Accelerator | Gmail `Oracle after:2026-12-01`（0 封）；`oracle` 全量（仅 2 封旧件） | 仅 2026-11-29 01:36 申请回执（`Thank you for applying to OCI Arm Accelerator`，oci-arm-accelerator-help_ww@oracle.com）与 2026-11-25 邮箱验证信；**无审核结果** | 仍在等，约 12-04/12-05 出结果；已有 runonce 检查在 2026-12-04 09:00，不另建 |
| Serv00 | Gmail `Serv00 after:2026-11-29`（0 封）；`serv00` 全量（0 封） | **0 封获批/拒批邮件**；72 小时窗口已于 2026-12-02 02:07 到 | 仍未获批（或邮件未到）；需复查 Serv00 面板/垃圾邮件——面板登录需浏览器，不在本任务内 |
| HelioHost Johnny | Gmail `HelioHost after:2026-11-29`（2 封，已读全文）；DNS + curl 实测 | **账号已建成**：`Account Created` 邮件 2026-12-02 08:17 CST（support@heliohost.org，ID 1a2341d347e2c5eb），此前 08:04 有 `Email Validation` 邮件。邮件称面板已激活，域名最多 2 小时生效；另称正迁移新控制面板，**用户不能自改 DNS、不能自加/删域名**，需找官方加域名。实测 12:30（建号后约 4 小时 13 分，已超 2 小时窗口）：DNS 解析到 **198.18.20.33**（10:16 时为 198.18.5.147，IP 已变）；HTTP 000（0.33s，空回复）、HTTPS 000（0.76s；直连无代理亦 000）；heliohost.org 主站 200 正常 | 账号已拿到，**站点仍未通**：可能仍在生效，或新账号尚未上传任何站点文件。已有的 12-02 14:00 与 12-03 09:00 复查保留，不另建 |

补充说明：本机 curl 走出口代理；直连（`--noproxy '*'`）0.07 秒即 000，系出口限制，以代理侧结果为准。

---

## 通用前提（三个候选共用）

### 要拷走的数据（只认这三样 + 备份里的库）

- `web/`（静态前端）、`api/`（FastAPI 代码，依赖见 `api/requirements.txt`：fastapi、uvicorn、bcrypt）、`data/`（`servers.json`、`models.json`、`tools.json`、`tutorials.json`、`forum_seed.json`）。
- **`data/forum.db` 必须取最新备份，绝不用工作区 `data/` 里的种子文件覆盖**：工作区 `~/workspace/resource-platform/data/` 里没有 `forum.db`，只有种子 JSON。最新备份在腾讯云本机 `backups/rp-YYYYMMDD-HHMM.tgz`（每天 03:30 打包，保留 14 天），异地副本在 InstaBox `/data/home/rp-backups/`（带 sha256，保留 14 天）。
- 备份方法（RECOVERY.md 第 3 条）：先停后端防写一半；`forum.db` 用 sqlite3 备份 API 取一致性快照，禁止直接 `cp` 运行中的库；打包后验证 `tar tzf` 能列出、`data/forum.db` 在包内、JSON 能解析、`PRAGMA integrity_check` 返回 `ok`。
- 恢复方法：解包后只覆盖 `data/` 下 5 个 JSON + `forum.db`，不动代码；`chown` 回运行用户；重启后端；验证首页各板块 + `GET /api/threads` + `GET /api/health` 返回 `{"ok":true}`。
- `RP_ADMIN_TOKEN` 只存在 systemd override（`/etc/systemd/system/resource-platform-api.service.d/override.conf` 的 `Environment` 行）或对应平台的环境变量里，**绝不写进代码、仓库、聊天**；换 token 后重启后端；验证：无 token / 错 token 调删除接口应返回 403。
- 部署脚本 `deploy/deploy.sh` 默认假定 Ubuntu 24.04 + apt + sudo + nginx + systemd，幂等、重跑不破坏已有数据；同步 `data/` 时用 `--update`，且会先备份已有的 `forum.db` 再恢复回去。非 Ubuntu 平台不能直接跑，见各手册。
- 安全基线（2026-12-02 用户定）：无个人信息残留复查、输入校验、限流（同 IP 10 分钟 5 次发帖 + nginx `limit_req`/`limit_conn`）、健康检查 + 自动重启、监控告警、备份。迁移后逐项复核，缺一项不算完成。

### 新站通用验证清单（切流量前必须全过）

1. `GET /api/health` 返回 `{"ok":true}`；首页 200；`/data/servers.json` 等 5 个 JSON 200 且内容为最新核对后版本。
2. 论坛：注册 → 登录 → 发帖 → 帖子列表可见；发帖限流生效（同 IP 10 分钟 5 次）；无 token 调删除返回 403。
3. `GET /data/forum.db` 必须拒绝（nginx 配置里 `deny all`；非 nginx 平台须等效拦截，绝不能让数据库文件被直接下载）。
4. 重启后端/重部署一次后帖子不丢（SQLite 持久化验证）。
5. 国内出口 + 国外出口各测首页与 `/api/health` 的状态码与耗时；记时间、出口、命令与原始输出。
6. 备份任务在跑（当天能产出新备份包且校验通过）；监控/告警接好。
7. 公开内容复查：无邮箱、手机号、账号名、机器名、实例 ID、IP、使用状态、积分/余额/到期等个人信息与使用信息。

### 切流量铁律（三个候选通用，逐字遵守）

- **切流量前必须报父代理确认，绝不擅自切换。** 全部验证清单通过 + 父代理点头后才能切。
- 腾讯云在新家稳定运行（至少观察一个完整备份周期 + 一次重启不丢数据）前一直留着，不提前下线。
- 注意：线上站当前是裸 IP（http://129.204.38.174/），没有绑定域名。所谓“切流量”实际是**发布新地址并更新入口**（B站简介、置顶评论、资源站介绍里放的新地址），不是改一条已有的域名解析；只有新平台给了域名/子域名后才涉及 DNS/域名绑定，且 HelioHost 当前用户不能自改 DNS（见手册 C），须走官方加域名。
- 切完后保留回滚路：腾讯云原站不动，入口改回即回滚；新站出问题先回滚再修，不在新站上边修边扛流量。

---

## 手册 A — Oracle Always Free（Arm Accelerator 获批后）

> 定位：**若获批，是六条标准全满足的唯一候选**。当前状态：等审核结果（约 12-04/12-05），通过率据说很低；未获批前本手册不执行。

### A(a) 六条标准复评方法（获批后逐项验证，记时间与原始输出）

1. 长期免费：进 OCI 控制台核对实例是否落在 Always Free 额度内（Arm 最多 4 OCPU/24GB，或 AMD 2 台 1 核/1G）；记条款链接与核实日期；确认超额度计费规则，不碰付费升级。
2. 能常驻不休眠：真 VPS，无休眠条款；验证实例连续运行 24 小时不被停；确认无单轮时长上限。
3. 有公网可达地址：分配公网 IPv4，记下 IP；安全列表（Security List）放行 80/443 入方向；确认能否绑自定义域名。
4. 国内国外都能访问：国内出口与国外出口各 curl 首页 + `/api/health`，记状态码与耗时；区域选择记下来（选离国内近的区域，如新加坡/东京，需实测定）。
5. 磁盘内存够：实例配置对照站需求（33MB 磁盘、50MB 内存），`df -h` / `free -m` 实测余量（磁盘 ≥100MB、内存 ≥200MB 余量）。
6. 不用绑卡：**关键验证**——Arm Accelerator 获批是否等于免卡开户。若获批后仍要求绑卡验证，立即停下并报父代理（用户无可用卡，虚拟卡 Oracle 明确不接受）；绝不替用户绑卡、绝不让用户在未确认前输卡。

### A(b) 部署步骤（真 Ubuntu VPS，`deploy.sh` 可直接用）

1. 建实例：Ubuntu 24.04，Arm 形状，公网 IPv4，安全列表放行 80/443（22 仅自己 IP）。
2. 把迁移包传到新机：`web/`、`api/`、`deploy/`、最新的 `data/*.json`，包根放 `/home/ubuntu/resource-platform`；`forum.db` 单独从最新备份包里恢复（见通用前提），不要从工作区种子生成。
3. 在包根跑 `bash deploy/deploy.sh`：装 nginx + python3-venv、建 venv 装 `requirements.txt`、配 nginx（含 `/api/` 反代到 127.0.0.1:8000、限流、`deny /data/forum.db`）、装 systemd 单元 `resource-platform-api`（`Restart=always`，5 秒拉起）。
4. 设 `RP_ADMIN_TOKEN`：`sudo systemctl edit resource-platform-api` 加 `Environment="RP_ADMIN_TOKEN=…"`（值自定，不进代码仓库），重启后端。
5. 域名就绪后按 `deploy/HTTPS-README.md` 用 certbot 配 HTTPS（Let's Encrypt 不给裸 IP 发证，有域名才能上 443；无域名先跑 80）。
6. 恢复备份任务与监控：`scripts/install.sh` 装每日 03:30 备份 cron（保留 14 天）与 5 分钟健康监控；异地备份拉取（InstaBox `pull_backup.sh`）改指新机；确认当天能产出新备份包且校验通过。

### A(c) 新站验证清单

通用验证清单 7 项全过；另加：`systemctl status resource-platform-api` 为 running；`sudo systemctl kill` 后端一次，5 秒内自动拉起且 `/api/health` 恢复；nginx `-t` 通过。

### A(d) 切流量步骤

1. 验证清单全过 → 写验证记录报父代理确认。
2. 父代理点头后：更新 B站简介/置顶评论与资源站介绍里的入口为新地址（域名优先于裸 IP）；腾讯云原站保持运行至少一个备份周期作回滚。
3. 切后 24 小时内复查新站健康、帖子数、备份产出；有异常立即改回腾讯云入口并报父代理。

---

## 手册 B — Serv00（获批后）

> 定位：现有清单里最接近的备选（长期免费、不休眠、不用绑卡；只缺独立公网 IP，但本站不强制独立 IP，子域名即可）。当前状态：**未获批**（2026-12-02 12:31 Gmail 0 封）；另部署要改——FreeBSD 不是 Linux。

### B(a) 六条标准复评方法（获批后逐项验证）

1. 长期免费：核对面板/条款：终身免费、无卡、无广告；**90 天不登录销号删数据**——保活责任写进清单（见 B(a) 第 7 项延伸）。
2. 能常驻不休眠：面板开 "Run your own applications"（允许后台常驻进程）；确认无休眠条款；实测进程连续跑 24 小时不被杀；无 SLA，接受。
3. 有公网可达地址：无独立公网 IP，只有 `login.serv00.net` 子域名 + 共享 IP；可开 3 个 TCP/UDP 端口（保留端口给 uvicorn 用）；确认 HTTPS 证书是否面板自动配。
4. 国内国外都能访问：服务器在波兰；国内出口与国外出口各测状态码与耗时，记延迟；无 SLA、无 CDN，先接受实测结果。
5. 磁盘内存够：3GB SSD、512MB 内存、15 进程；站需 33MB/50MB，余量足；`df`/`ps` 实测。
6. 不用绑卡：注册全程无付款步骤，已满足；确认免费档升级不会误触付费。
7. 账号保活：90 天不登录销号——**每 60 天登录一次面板**（留 30 天缓冲），责任人小黑，写进定期检查。

### B(b) 部署步骤（FreeBSD，`deploy.sh` 不能直接用）

1. 面板先开：登录 Serv00 面板 → "Run your own applications" 开常驻进程权限 → 保留 1 个 TCP 端口（记端口号，如 `PORT`）给 uvicorn；建网站（Website）指向应用目录，面板做反代到 `127.0.0.1:$PORT`。
2. 传包：`web/`、`api/`、`data/*.json` 传到 `~/domains/<子域名>/` 下对应位置；`forum.db` 从最新备份包恢复（sqlite3 备份 API 快照法，见通用前提）。
3. Python 环境：FreeBSD 无 apt/nginx/systemd——用 `pkg` 或面板自带 Python 建 venv（`python3 -m venv`），`pip install -r api/requirements.txt`（fastapi、uvicorn、bcrypt）；确认 Python ≥3.11。
4. 起后端：`~/resource-platform/venv/bin/uvicorn api.main:app --host 127.0.0.1 --port $PORT`，WorkingDirectory 必须是包根（`api/` 下无 `__init__.py`，靠包根在 `sys.path` 上导入，见 service 模板注释）；用面板常驻进程或 cron `@reboot` 保活（systemd 不可用，保活方式以面板实测为准）。
5. Web 层：静态 `web/` 与 `/data/*.json` 由面板网站根目录提供；`/api/` 由面板反代到 `127.0.0.1:$PORT`；**必须等效实现**：`GET /data/forum.db` 拒绝、`/data/` 只允许 GET/HEAD、`/api/` 限流（同 IP 10 分钟 5 次发帖在应用层已有，面板层能加则加）。
6. `RP_ADMIN_TOKEN` 放面板环境变量或启动脚本的环境里，不进代码仓库；验证无 token 调删除返回 403。
7. **SQLite 持久化须验证**：确认 `forum.db` 放在 home 目录持久区；重启后端与重部署各一次，帖子数不变才算通过；备份：每天把 `data/` 打包（sqlite3 备份 API 快照 + 5 个 JSON），包存站外（拉回 InstaBox 或云端），保留 14 天，备份脚本用 FreeBSD cron（`crontab -e`）跑。

### B(c) 新站验证清单

通用验证清单 7 项全过；另加：面板常驻进程重启后自动拉起；FreeBSD 下 `PRAGMA integrity_check` 为 `ok`；波兰节点国内访问耗时记入验证记录（若国内打不开或过慢，报父代理定夺，不擅自接受）。

### B(d) 切流量步骤

同通用铁律：验证全过 → 报父代理确认 → 更新入口为 Serv00 子域名（HTTPS 由面板证书）→ 腾讯云留作回滚至少一个备份周期 → 切后 24 小时复查。

---

## 手册 C — HelioHost Johnny（账号已建、站点未通）

> 定位：第三备选。当前状态：**账号已建成**（2026-12-02 08:17 CST 邮件确认），但截至 12:30 域名仍不通（HTTP/HTTPS 均 000，DNS 198.18.20.33）；部署方式（Plesk + ASGI）**未验证**，是本手册最大的不确定项。

### C(a) 六条标准复评方法（站点通了之后逐项验证）

1. 长期免费：终身免费，无月费；记条款链接与核实日期。
2. 能常驻不休眠：无自动休眠，但**每 30 天登录一次否则销号**（保活：每 20 天登录一次，留 10 天缓冲）；无 SLA；Johnny 是实验性服务器，2026-05 曾出存储故障；超每日公平份额（约 1 万 CPU 秒）会被停——轻量论坛够用，流量突增可能被限，须在验证记录里记下来。
3. 有公网可达地址：共享主机，无独立公网 IP，只有共享 IP + 免费子域名 `zhangyunxiao656.heliohost.org`；HTTPS 证书是否 Plesk 自动配，待验证；**用户不能自改 DNS、不能自加/删域名**（2026-12-02 08:17 邮件原文），要加域名须找官方——切流量若需绑域名，提前走官方渠道。
4. 国内国外都能访问：美国服务器，无 CDN；国内出口与国外出口各测状态码与耗时；国内速度未测，先不承诺。
5. 磁盘内存够：1000MB 存储（站 33MB）；内存为共享池配额，未公布具体 MB 数，只有限额——实测跑起来后看够不够，记下来。
6. 不用绑卡：免费注册，无需卡，已满足。
7. 账号保活：30 天登录一次（见第 2 项），责任人小黑。

### C(b) 部署步骤（Plesk 共享主机，用户不能自配 nginx；FastAPI 是 ASGI，未验证）

1. 先等域名通：邮件称最多 2 小时生效，但 12:30（建号后约 4 小时）仍不通；继续按已有安排复查（12-02 14:00、12-03 09:00）。域名通之前不部署。
2. 进 Plesk 面板确认 Python 支持：Plesk 跑 Python 应用走 Passenger（WSGI）；本站 FastAPI 是 ASGI（uvicorn），**需用 a2wsgi 之类转接或改部署方式，未验证**。验证步骤：
   - a. 面板建 Python 应用，先跑一个最小 FastAPI + a2wsgi 的 hello world，确认能经 Plesk 对外访问；
   - b. 通了再上传本站 `api/` + `web/` + `data/`；不通则停下报父代理——**不擅自改应用架构**（如把 FastAPI 改成 Flask/WSGI），改架构须父代理定。
3. 传包：`web/` 静态文件放 Plesk 网站根目录；`api/` 放 Python 应用目录；`data/*.json` + 从最新备份恢复的 `forum.db` 放应用数据目录（须在网站根之外或配拒绝访问，**绝不能让 `forum.db` 被直接下载**）。
4. Web 层：nginx 由 Plesk 托管，用户不能自配；本站 `nginx.conf`（静态 + `/api/` 反代到 127.0.0.1:8000、限流、`deny /data/forum.db`）须改由 Plesk 方式实现——Plesk 里配 `/api/` 指向 Python 应用、静态走网站根目录；限流用应用层（发帖同 IP 10 分钟 5 次已有）+ Plesk 能加的规则补。
5. `RP_ADMIN_TOKEN` 放 Plesk 应用环境变量里，不进代码仓库；验证无 token 调删除返回 403。
6. SQLite 持久化须验证：确认 `forum.db` 放在 Plesk 持久目录（重部署/面板重启不丢）；重启应用与重部署各一次，帖子数不变才算通过；备份：每天打包 `data/`（sqlite3 备份 API 快照 + 5 个 JSON）拉到站外保留 14 天，备份触发方式以 Plesk 计划任务（Scheduled Tasks）实测为准。

### C(c) 新站验证清单

通用验证清单 7 项全过；另加：a2wsgi 转接 hello world 先通、再通本站；Plesk 重启应用后帖子不丢；`GET /data/forum.db` 被拒；国内访问耗时记入记录。

### C(d) 切流量步骤

同通用铁律：验证全过 → 报父代理确认 → 更新入口为 `https://zhangyunxiao656.heliohost.org/`（域名绑定若需官方加，提前走邮件/Discord/论坛找官方）→ 腾讯云留作回滚至少一个备份周期 → 切后 24 小时复查。**在 a2wsgi 转接验证通过前，不排切流量时间。**

---

## 下一步盯梢（时间表）

| 时间 | 查什么 | 方式 |
|---|---|---|
| 2026-12-02 14:00（已有安排，不另建） | HelioHost 域名是否通（DNS + curl http/https） | 复查任务 |
| 2026-12-03 09:00（已有安排，不另建） | HelioHost 域名复查；Serv00 Gmail 复查（获批否） | 复查任务 |
| 2026-12-04 09:00（已有 runonce，不另建） | Oracle Arm Accelerator 审核结果（Gmail 查结果邮件） | runonce 任务 |
| 2026-12-02 12:31 之后随时 | Serv00 面板登录状态（需浏览器/用户侧查，Gmail 里 0 封不能证明拒批，也可能只是还没发） | 浏览器任务或用户确认 |
| 2026-12-28 前 | 到期检查前必须定好新去处（腾讯云 2026-12-31 16:19 到期） | 到期检查 cron |

优先级：Serv00 获批复查 → 获批即按手册 B 搭验证站（FreeBSD 部署 + SQLite 持久化 + 国内测速）；同步等 Oracle 结果（12-04/12-05，获批即按手册 A，六条全满足）；HelioHost 待域名通 + a2wsgi 验证通过后按手册 C 作第二备选。三者都不成，再按评估里的复评清单找新机。
