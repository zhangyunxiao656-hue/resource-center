# 资源平台 Railway 镜像 — 部署说明（2026-12-02）

## 已完成（本地验证通过）
- `Dockerfile`：python:3.12-slim，装依赖，复制 api/ + web/ + data/，跑 `uvicorn railway_entry:app`。
- `railway_entry.py`：在 FastAPI app 上挂静态 web/（`/`），`/api/*` 优先。单进程同时跑 API + 静态站，不用 nginx。
- 本地实测（uvicorn 真跑）：`/api/health` 200、`/` 200（11099 字节）、`/orders.html` 200、`/api/threads` 200（种子 4 条帖子）。全部通过。
- git 已初始化并提交（commit 1837584），`.gitignore` 已排除 *.db、order_uploads/、.env。

## 部署步骤（待做）
1. GitHub 建仓库（例：`resource-center`），把本目录 push 上去。
   - `gh` 未登录；用浏览器登录 GitHub（账号 zhangyunxiao656-hue，保险库有密码）建库，或用 token 配 `gh auth login`。
2. Railway 建项目 → 选 GitHub 仓库部署 → 识别到 Dockerfile 自动构建。
3. Railway 环境变量（必须）：
   - `RP_ADMIN_TOKEN`：给镜像新生成一个 64 位随机串，**不要复用腾讯云那个**。
   - `RP_SMTP_*`：先不设，等 freedomain/baoku.work.gd + Resend 链路通了再配。
   - `RP_DB`：不设，默认 `./api/forum.db`（容器内）。
4. 部署后验证：首页、orders.html、/api/health、/api/threads 都要 200；再从国内（Mac 直连）和国外（Mac 美国出口）各测一次。
5. 推广：国内外都推（用户 2026-12-02 20:48 定）。腾讯云仍是主站，镜像稳定后再考虑切流；切流前先报用户确认。

## 注意
- 论坛数据：首次启动从 `data/forum_seed.json` 种子；**不要**把腾讯云的 forum.db 拷过来（旧数据含已清理内容），用最新备份恢复才行。
- Railway 免费试用额度有限（约 $5），只做镜像验证和短期推广，不要当长期主站。
- 镜像和主站数据不互通（各用各的 forum.db），论坛帖子不会同步。
