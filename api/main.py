"""免费资源中心 - 论坛后端 (FastAPI + 标准库 sqlite3, 无 ORM)

运行: uvicorn api.main:app --host 127.0.0.1 --port 8000
环境变量:
  RP_DB           SQLite 文件路径, 默认 ./forum.db
  RP_ADMIN_TOKEN  管理员 token, 不设时删除/管理接口一律 403
  RP_SMTP_HOST / RP_SMTP_PORT / RP_SMTP_USER / RP_SMTP_PASS / RP_SMTP_FROM / RP_SMTP_TLS
                  邮件发送配置; 不配则注册后账号为"待验证", 由管理员在管理后台核验
                  (POST /api/admin/users/{id}/verify), 或配好 SMTP 后用户自助收码验证.
                  生产发信邮箱由站长决定后配置, 不要把密码写进代码/仓库.
种子: 启动时库为空, 读 ../data/forum_seed.json (相对本文件上一级的 data/)

安全要点 (不要绕过):
- 密码只存 bcrypt 哈希, 绝不明文; 会话 token 只存 sha256 哈希.
- 所有 SQL 一律参数化 (? 占位符), 不拼接用户输入.
- 发帖/回帖须登录 (Bearer 会话); 读帖子公开.
- 删帖与管理接口只认 X-Admin-Token (RP_ADMIN_TOKEN).
- 不留万能密码/暗门; 邮箱、IP、密码哈希只存库里, 公开接口绝不返回.
- IP 记录: 取 X-Forwarded-For 首个 + 直连 IP, 两者都记; 用户用 VPN/代理时
  记到的就是代理出口 IP, 如实记录、如实标注, 不声称能拿到代理后的真实 IP.
- 访问日志: 中间件记每次 API 访问 (IP、XFF、UA、方法、路径、时间、关联用户),
  AI 爬虫按 User-Agent 单独标记; 90 天以上由每日核对脚本清理.
"""
import hashlib
import json
import os
import re
import secrets
import smtplib
import sqlite3
import time
from collections import defaultdict, deque
from email.message import EmailMessage
from pathlib import Path

import bcrypt
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator
from starlette.middleware.base import BaseHTTPMiddleware

DB_PATH = os.environ.get("RP_DB") or str(Path(__file__).resolve().parent / "forum.db")
ADMIN_TOKEN = os.environ.get("RP_ADMIN_TOKEN") or ""
SEED_PATH = Path(__file__).resolve().parent.parent / "data" / "forum_seed.json"

SMTP_HOST = os.environ.get("RP_SMTP_HOST") or ""
SMTP_PORT = int(os.environ.get("RP_SMTP_PORT") or "587")
SMTP_USER = os.environ.get("RP_SMTP_USER") or ""
SMTP_PASS = os.environ.get("RP_SMTP_PASS") or ""
SMTP_FROM = os.environ.get("RP_SMTP_FROM") or SMTP_USER
SMTP_TLS = (os.environ.get("RP_SMTP_TLS") or "1") == "1"
SMTP_SSL = (os.environ.get("RP_SMTP_SSL") or "0") == "1"

CATEGORIES = ["新人必看", "免费云服务器", "免费AI", "免费工具", "资源分享", "求助问答"]
FORBIDDEN_SUBSTRINGS = ["<script", "javascript:"]

RATE_LIMIT_WINDOW = 600  # 秒
RATE_LIMIT_MAX = 5       # 同一 IP 10 分钟内最多发 5 次 (发帖+回帖合计)
LOGIN_LIMIT_MAX = 5      # 同一 IP+用户名 10 分钟最多 5 次登录尝试
REGISTER_LIMIT_MAX = 3   # 同一 IP 1 小时最多注册 3 个账号
CODE_TTL = 900           # 验证码 15 分钟有效
CODE_MAX_ATTEMPTS = 5
SESSION_TTL = 7 * 24 * 3600  # 会话 7 天

# ---------- 作业接单 (公开下单, 无需登录; 接单方在后台人工处理) ----------
# 类型与改版 orders.html 前端下拉框一致 (2026-12-03 定稿 9 类); 改前端类型必须同步改这里,
# 否则提交会被后端以"类型不合法"打回。
ORDER_TYPES = ["理工", "计算机", "经管", "医学", "法学", "文科", "设计", "论文", "其他"]
# 作业类型 (2026-12-03 按全网需求调研新增): 与科目类型分开, 下单时两个都要选, 与改版 orders.html 前端下拉框同步。
# 覆盖调研里需求最大的服务类目; 毕设全套代写用户 2026-12-03 17:41 定可以接, 条件: 写清免责声明与内容效益问题, 不保证提交后没问题
# (法律风险提示: 《科学技术进步法》第104条第3款禁买卖代写论文, 免责声明须写明仅供学习参考、不保证查重/答辩/成绩); 网课代修已在不接清单里, 不列。
ORDER_SERVICE_TYPES = ["课程作业", "课程设计", "数据分析", "MATLAB 仿真", "数学建模",
                       "单片机/嵌入式", "机器学习/深度学习", "实验报告", "文献综述/开题报告",
                       "查重/降重/润色", "PPT/视频", "金融/商科建模", "毕设辅导",
                       "毕设全套代写", "普通论文写作与撰写", "留学生作业",
                       "虚幻引擎 (UE) 制作", "3D 建模", "Unity 游戏开发", "网站/小程序开发",
                       "CAD 制图", "平面设计", "视频剪辑/动画", "电路仿真/PCB",
                       "翻译/英语", "简历/求职材料", "其他"]
# 服务档位 (2026-12-03 用户定低中高端): 经济版 ×1.0、标准版 ×1.5 (主推)、尊享版 ×2.0;
# 档位最低价随档位系数走 (经济版 ¥30/普通论文 ¥15、标准版 ¥45/¥23、尊享版 ¥60/¥30);
# 免费修改次数: 经济版 1 次、标准版 3 次、尊享版 5 次 (与 orders.html 档位说明同步)。
ORDER_TIERS = ["经济版", "标准版", "尊享版"]
TIER_MULTIPLIER = {"经济版": 1.0, "标准版": 1.5, "尊享版": 2.0}
# 接单不接的关键词: 与改版 orders.html 前端 BLOCKED_WORDS 一致, 后端也要拦,
# 防止直接调 /api/orders 接口绕过前端拦截。
ORDER_BLOCKED_WORDS = ["考试", "测试", "测验", "替考", "代考", "包过", "包满分",
                       "代上网课", "代上课", "学校账号", "期刊发表保证"]
ORDER_STATUSES = ["pending_clarify", "clarified", "quoted", "deposit_pending",
                  "deposit_paid", "in_progress", "sample_ready", "balance_paid",
                  "in_review", "delivered", "revising", "done", "rejected"]
ORDER_STATUS_LABEL = {"pending_clarify": "待问清要求", "clarified": "要求已确认",
                      "quoted": "已报价", "deposit_pending": "待付定金",
                      "deposit_paid": "已付定金", "in_progress": "制作中",
                      "sample_ready": "小样已出/待付尾款", "balance_paid": "已付尾款",
                      "in_review": "待交付核验", "delivered": "已交付",
                      "revising": "修改中", "done": "已完成", "rejected": "不接"}
# 订单反馈 (2026-12-03 整改: 客服/售后/反馈): 客户凭订单号提交问题与反馈,
# 只进管理后台, 不公开。状态: open 待处理 / handling 处理中 / resolved 已解决。
ORDER_FEEDBACK_CATEGORIES = ["质量问题", "交付问题", "修改要求", "投诉", "建议", "其他"]
ORDER_FEEDBACK_STATUSES = ["open", "handling", "resolved"]
ORDER_FEEDBACK_LABEL = {"open": "待处理", "handling": "处理中", "resolved": "已解决"}
ORDER_FILE_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
                    ".txt", ".md", ".zip", ".rar", ".7z", ".png", ".jpg", ".jpeg",
                    ".py", ".java", ".c", ".cpp", ".js", ".html", ".csv",
                    # 2026-12-03 扩充 (用户定: 增加上传范围): 代码/数据/工程类
                    ".ipynb", ".css", ".php", ".go", ".rs", ".sql", ".r", ".m",
                    ".sh", ".ts", ".tsx", ".vue", ".kt", ".swift", ".scala",
                    ".json", ".xml", ".yaml", ".yml",
                    # CAD / 工程制图
                    ".dwg", ".dxf", ".stp", ".step", ".iges", ".igs",
                    # 数据分析 / 数学
                    ".mat", ".slx", ".sav", ".dta", ".tex", ".bib",
                    # 图片 / 媒体
                    ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff",
                    ".mp4", ".mov", ".mp3", ".wav",
                    # 文档 / 压缩
                    ".rtf", ".odt", ".ods", ".odp", ".tar", ".gz", ".psd", ".ai"}
ORDER_MAX_FILE_BYTES = 50 * 1024 * 1024  # 单个文件 50MB (nginx 侧 /api/orders 另放 60m)
ORDER_UPLOAD_DIR = Path(DB_PATH).parent / "order_uploads"
ORDER_LIMIT_WINDOW = 3600  # 同一 IP 1 小时最多下 3 单
ORDER_LIMIT_MAX = 3
# 只有整段都是这类空话才拒收 (要求本身写得短但具体的不拦, 只拦 <20 字)
ORDER_VAGUE_PHRASES = {"帮我写一下", "请帮我完成", "帮我做一下", "急", "尽快完成",
                       "代做", "代写", "帮我写", "快点", "在线等"}

_rate: dict[str, deque] = defaultdict(deque)
_login_rate: dict[str, deque] = defaultdict(deque)
_register_rate: dict[str, deque] = defaultdict(deque)
_order_rate: dict[str, deque] = defaultdict(deque)
_feedback_rate: dict[str, deque] = defaultdict(deque)

# 常见 AI 爬虫 UA 特征 (小写子串匹配, 用于单独标记; 命中不拦截, 只留痕)
AI_CRAWLERS = [
    ("gptbot", "GPTBot"), ("oai-searchbot", "OAI-SearchBot"),
    ("claudebot", "ClaudeBot"), ("anthropic-ai", "anthropic-ai"),
    ("ccbot", "CCBot"), ("perplexitybot", "PerplexityBot"),
    ("google-extended", "Google-Extended"), ("applebot-extended", "Applebot-Extended"),
    ("meta-externalagent", "Meta-ExternalAgent"), ("bytespider", "Bytespider"),
    ("cohere-ai", "cohere-ai"), ("duckassistbot", "DuckAssistBot"),
    ("omgilibot", "omgilibot"), ("mistralai-user", "MistralAI-User"),
    ("deepseekbot", "DeepSeekBot"), ("facebookcatalog", "facebookcatalog"),
]

app = FastAPI(title="免费资源中心论坛 API", docs_url=None, redoc_url=None, openapi_url=None)


def get_conn():
    conn = sqlite3.connect(DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def _add_column(conn, table, coldef):
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]
    name = coldef.split()[0]
    if name not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {coldef}")


def init_db():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS threads (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS replies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id INTEGER NOT NULL REFERENCES threads(id) ON DELETE CASCADE,
                author TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                is_verified INTEGER NOT NULL DEFAULT 0,
                is_banned INTEGER NOT NULL DEFAULT 0,
                is_admin INTEGER NOT NULL DEFAULT 0,
                register_ip TEXT,
                register_xff TEXT,
                last_login_ip TEXT,
                last_login_xff TEXT,
                last_login_at INTEGER,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS email_codes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                email TEXT NOT NULL,
                code_hash TEXT NOT NULL,
                purpose TEXT NOT NULL DEFAULT 'register',
                expires_at INTEGER NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL,
                last_ip TEXT,
                last_xff TEXT,
                user_agent TEXT
            );
            CREATE TABLE IF NOT EXISTS login_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username_attempt TEXT,
                ip TEXT,
                xff TEXT,
                user_agent TEXT,
                success INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS access_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ip TEXT,
                xff TEXT,
                user_agent TEXT,
                method TEXT,
                path TEXT,
                status INTEGER,
                user_id INTEGER,
                is_ai_crawler INTEGER NOT NULL DEFAULT 0,
                crawler_name TEXT,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                subject TEXT NOT NULL,
                type TEXT NOT NULL,
                service_type TEXT NOT NULL DEFAULT '课程作业',
                tier TEXT NOT NULL DEFAULT '标准版',
                software_version TEXT NOT NULL DEFAULT '',
                requirements TEXT NOT NULL,
                deadline TEXT,
                contact TEXT NOT NULL,
                school TEXT NOT NULL DEFAULT '',
                total_amount INTEGER NOT NULL DEFAULT 0,
                deposit_amount INTEGER NOT NULL DEFAULT 0,
                balance_amount INTEGER NOT NULL DEFAULT 0,
                deposit_paid_at INTEGER NOT NULL DEFAULT 0,
                final_paid_at INTEGER NOT NULL DEFAULT 0,
                sample_delivered_at INTEGER NOT NULL DEFAULT 0,
                collision_note TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'pending_clarify',
                revision_count INTEGER NOT NULL DEFAULT 0,
                price_note TEXT NOT NULL DEFAULT '',
                ip TEXT,
                xff TEXT,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS order_files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                stored_name TEXT NOT NULL,
                original_name TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS order_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                status TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS order_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                contact TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open',
                response TEXT NOT NULL DEFAULT '',
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payment_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key TEXT NOT NULL UNIQUE,
                order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
                amount_cents INTEGER NOT NULL,
                kind TEXT NOT NULL DEFAULT 'deposit',
                status TEXT NOT NULL DEFAULT 'unused',
                created_at INTEGER NOT NULL,
                used_at INTEGER NOT NULL DEFAULT 0,
                used_by_order TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_payment_keys_order ON payment_keys(order_id, kind, status);
            CREATE INDEX IF NOT EXISTS idx_threads_created ON threads(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_replies_thread ON replies(thread_id, created_at ASC);
            CREATE INDEX IF NOT EXISTS idx_access_created ON access_logs(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_access_ip ON access_logs(ip, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_login_user ON login_logs(user_id, created_at DESC);
            """
        )
        # 老库升级: 帖子表补 IP/用户关联列
        for table in ("threads", "replies"):
            _add_column(conn, table, "author_user_id INTEGER")
            _add_column(conn, table, "author_ip TEXT")
            _add_column(conn, table, "author_xff TEXT")
        # 老库升级: 订单表补作业类型与软件版本列 (2026-12-03 需求调研新增)
        _add_column(conn, "orders", "service_type TEXT NOT NULL DEFAULT '课程作业'")
        _add_column(conn, "orders", "software_version TEXT NOT NULL DEFAULT ''")
        # 老库升级: 订单表补服务档位列 (2026-12-03 低中高端: 经济/标准/尊享)
        _add_column(conn, "orders", "tier TEXT NOT NULL DEFAULT '标准版'")
        # 老库升级: 订单表补交付格式列 (2026-12-14 下单先问格式)
        _add_column(conn, "orders", "delivery_format TEXT NOT NULL DEFAULT ''")
        # 老库升级: 订单表补学校/金额/防撞列 (2026-12-03 整改: 付款状态断链、定金比例、
        # 同校同题防撞、一单一卖; 金额单位为分)
        _add_column(conn, "orders", "school TEXT NOT NULL DEFAULT ''")
        _add_column(conn, "orders", "total_amount INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "deposit_amount INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "balance_amount INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "deposit_paid_at INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "final_paid_at INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "sample_delivered_at INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "collision_note TEXT NOT NULL DEFAULT ''")
        # 老库升级: 用户表补管理员角色列 (2026-12-05 管理后台账号化)
        _add_column(conn, "users", "is_admin INTEGER NOT NULL DEFAULT 0")
        # 老库升级: 订单表补字数/页数列 (2026-12-05 缺失信息显现: 前台计算器用的字数/页数要存下来,
        # 管理后台才能在对应位置显示“缺失信息”)
        _add_column(conn, "orders", "words INTEGER NOT NULL DEFAULT 0")
        _add_column(conn, "orders", "pages INTEGER NOT NULL DEFAULT 0")
        # 老库升级: 订单文件表补类型列 (2026-12-05 成品交付: 区分客户上传的要求文件
        # requirement 与管理员上传的成品文件 deliverable, 客户查进度时可下载成品)
        _add_column(conn, "order_files", "kind TEXT NOT NULL DEFAULT 'requirement'")
        conn.commit()
        count = conn.execute("SELECT COUNT(*) FROM threads").fetchone()[0]
        if count == 0:
            seed_db(conn)
    finally:
        conn.close()


def seed_db(conn):
    """库为空时写入种子帖; 没有种子文件就跳过."""
    if not SEED_PATH.is_file():
        return
    try:
        data = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    except Exception:
        return
    if not isinstance(data, list):
        return
    now = int(time.time())
    for item in data:
        if not isinstance(item, dict):
            continue
        category = item.get("category")
        title = item.get("title")
        author = item.get("author")
        content = item.get("content")
        if category not in CATEGORIES:
            continue
        if not (isinstance(title, str) and 3 <= len(title) <= 80):
            continue
        if not (isinstance(author, str) and 1 <= len(author) <= 20):
            continue
        if not (isinstance(content, str) and 1 <= len(content) <= 5000):
            continue
        cur = conn.execute(
            "INSERT INTO threads (category, title, author, content, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (category, title, author, content, now),
        )
        thread_id = cur.lastrowid
        for rep in item.get("replies") or []:
            if not isinstance(rep, dict):
                continue
            ra, rc = rep.get("author"), rep.get("content")
            if not (isinstance(ra, str) and 1 <= len(ra) <= 20):
                continue
            if not (isinstance(rc, str) and 1 <= len(rc) <= 5000):
                continue
            conn.execute(
                "INSERT INTO replies (thread_id, author, content, created_at)"
                " VALUES (?, ?, ?, ?)",
                (thread_id, ra, rc, now),
            )
    conn.commit()


# ---------- IP / UA 工具 ----------
def client_ips(request: Request):
    """返回 (直连 IP, X-Forwarded-For 首个). XFF 可能为代理链, 只取首个并如实存."""
    remote = request.client.host if request.client else "unknown"
    xff = request.headers.get("x-forwarded-for") or ""
    first = xff.split(",")[0].strip() if xff else ""
    return remote, first


def detect_ai_crawler(ua: str):
    low = (ua or "").lower()
    for needle, name in AI_CRAWLERS:
        if needle in low:
            return 1, name
    return 0, None


class AccessLogMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp = await call_next(request)
        try:
            if request.url.path != "/api/health":
                remote, xff = client_ips(request)
                ua = request.headers.get("user-agent") or ""
                is_ai, crawler = detect_ai_crawler(ua)
                uid = None
                auth = request.headers.get("authorization") or ""
                if auth.startswith("Bearer "):
                    uid = _user_id_by_token(auth[7:].strip())
                conn = get_conn()
                try:
                    conn.execute(
                        "INSERT INTO access_logs (ip, xff, user_agent, method, path, status,"
                        " user_id, is_ai_crawler, crawler_name, created_at)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (remote, xff, ua[:300], request.method, request.url.path[:200],
                         resp.status_code, uid, is_ai, crawler, int(time.time())),
                    )
                    conn.commit()
                finally:
                    conn.close()
        except Exception:
            pass  # 日志失败绝不能影响正常响应
        return resp


app.add_middleware(AccessLogMiddleware)


def _user_id_by_token(token: str):
    if not token:
        return None
    try:
        conn = get_conn()
        try:
            row = conn.execute(
                "SELECT user_id FROM sessions WHERE token_hash = ? AND expires_at > ?",
                (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
            ).fetchone()
            return row["user_id"] if row else None
        finally:
            conn.close()
    except Exception:
        return None


def get_current_user(request: Request):
    auth = request.headers.get("authorization") or ""
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="请先登录")
    token = auth[7:].strip()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?",
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=401, detail="登录已过期, 请重新登录")
        if row["is_banned"]:
            raise HTTPException(status_code=403, detail="账号已被封禁")
        if not row["is_verified"]:
            raise HTTPException(status_code=403, detail="邮箱未验证")
        return row
    finally:
        conn.close()


def _contact_suffix(contact: str) -> str:
    """下单联系方式的后四位校验码 (2026-12-05 成品下载加严): 手机号取后 4 位数字;
    邮箱取 @ 前部分的后 4 位; 微信号/QQ 取后 4 位字符. 返回 '' 表示无法生成 (不校验)."""
    c = (contact or "").strip()
    if not c:
        return ""
    if re.fullmatch(r"1\d{10}", c):
        return c[-4:]
    if "@" in c:
        local = c.split("@", 1)[0]
        return local[-4:] if len(local) >= 4 else local
    return c[-4:] if len(c) >= 4 else c


def check_forbidden(text: str):
    lowered = text.lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in lowered:
            raise HTTPException(status_code=400, detail="内容包含不允许的字符/协议")


def _hit_limit(store, key, window, max_n):
    now = time.time()
    dq = store[key]
    while dq and dq[0] <= now - window:
        dq.popleft()
    if len(dq) >= max_n:
        return False
    dq.append(now)
    return True


def check_rate_limit(request: Request):
    ip = request.client.host if request.client else "unknown"
    if not _hit_limit(_rate, ip, RATE_LIMIT_WINDOW, RATE_LIMIT_MAX):
        raise HTTPException(status_code=429, detail="发帖太频繁, 请 10 分钟后再试")


def _admin_user_from_session(request):
    """从 Bearer 会话里取管理员用户; 不是管理员会话返回 None (不抛错)."""
    auth = request.headers.get("authorization") or ""
    if not auth.startswith("Bearer "):
        return None
    token = auth[7:].strip()
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id"
            " WHERE s.token_hash = ? AND s.expires_at > ?",
            (hashlib.sha256(token.encode()).hexdigest(), int(time.time())),
        ).fetchone()
        if row is None or row["is_banned"] or not row["is_verified"]:
            return None
        is_admin = row["is_admin"] if "is_admin" in row.keys() else 0
        return row if is_admin else None
    finally:
        conn.close()


def require_admin(request, x_admin_token: str | None):
    """管理员鉴权 (2026-12-05 账号化): 以下任一通过即可.
    方式一: X-Admin-Token (站长持有, 兼容旧入口);
    方式二: 登录账号本身是管理员 (users.is_admin=1 的有效会话)."""
    if ADMIN_TOKEN and x_admin_token == ADMIN_TOKEN:
        return
    if _admin_user_from_session(request) is not None:
        return
    raise HTTPException(status_code=403, detail="需要管理员权限")


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def send_verify_code(email: str, code: str) -> bool:
    """发验证码邮件; 未配 SMTP_HOST 返回 False (由管理员核验路径兜底).
    SMTP_USER 为空时不做登录 (本地调试发信/无认证发信可用)."""
    if not SMTP_HOST:
        return False
    msg = EmailMessage()
    msg["Subject"] = "免费资源中心论坛 - 邮箱验证码"
    msg["From"] = SMTP_FROM
    msg["To"] = email
    msg.set_content(
        f"你的邮箱验证码是: {code}\n15 分钟内有效, 请勿转发给他人。\n"
        f"如果你没有注册免费资源中心论坛, 请忽略这封邮件。\n"
    )
    try:
        if SMTP_SSL:
            server = smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=15)
        else:
            server = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            if SMTP_TLS:
                server.starttls()
        if SMTP_USER:
            server.login(SMTP_USER, SMTP_PASS)
        server.send_message(msg)
        server.quit()
        return True
    except Exception:
        return False


# ---------- 请求模型 ----------
USERNAME_RE = re.compile(r"^[A-Za-z0-9_\u4e00-\u9fa5]{3,20}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class RegisterIn(BaseModel):
    username: str
    email: str
    password: str

    @field_validator("username")
    @classmethod
    def _username(cls, v):
        if not USERNAME_RE.match(v or ""):
            raise ValueError("用户名需 3-20 字, 仅字母/数字/下划线/中文")
        return v

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        if not EMAIL_RE.match(v or "") or len(v) > 100:
            raise ValueError("邮箱格式不正确")
        return v.lower()

    @field_validator("password")
    @classmethod
    def _password(cls, v):
        if not (8 <= len(v or "") <= 64):
            raise ValueError("密码需 8-64 位")
        return v


class VerifyIn(BaseModel):
    email: str
    code: str

    @field_validator("code")
    @classmethod
    def _code(cls, v):
        if not re.fullmatch(r"\d{6}", v or ""):
            raise ValueError("验证码为 6 位数字")
        return v


class LoginIn(BaseModel):
    username: str
    password: str


class ThreadCreate(BaseModel):
    category: str
    title: str
    content: str

    @field_validator("category")
    @classmethod
    def _category(cls, v):
        if v not in CATEGORIES:
            raise ValueError("category 不合法")
        return v

    @field_validator("title")
    @classmethod
    def _title(cls, v):
        if not (3 <= len(v) <= 80):
            raise ValueError("标题需 3-80 字")
        return v

    @field_validator("content")
    @classmethod
    def _content(cls, v):
        if not (1 <= len(v) <= 5000):
            raise ValueError("内容需 1-5000 字")
        return v


class ReplyCreate(BaseModel):
    content: str

    @field_validator("content")
    @classmethod
    def _content(cls, v):
        if not (1 <= len(v) <= 5000):
            raise ValueError("内容需 1-5000 字")
        return v


@app.on_event("startup")
def on_startup():
    init_db()


@app.get("/api/health")
def health():
    return {"ok": True}


# ---------- 小黑总控小程序实时快照 ----------
# 小程序 utils/api.js 每 60 秒拉一次; 数据文件 api/miniapp_snapshot.json,
# 更新快照只需替换该文件, 不用改代码重启 (接口每次请求都重读文件)。
SNAPSHOT_PATH = Path(__file__).resolve().parent / "miniapp_snapshot.json"


@app.get("/api/miniapp/snapshot")
def miniapp_snapshot():
    try:
        with open(SNAPSHOT_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="snapshot not available")
    data["source"] = "实时"
    return data


# ---------- 注册 / 登录 ----------
@app.post("/api/auth/register", status_code=201)
def register(payload: RegisterIn, request: Request):
    remote, xff = client_ips(request)
    if not _hit_limit(_register_rate, remote, 3600, REGISTER_LIMIT_MAX):
        raise HTTPException(status_code=429, detail="注册太频繁, 请 1 小时后再试")
    conn = get_conn()
    try:
        dup = conn.execute(
            "SELECT id FROM users WHERE username = ? OR email = ?",
            (payload.username, payload.email),
        ).fetchone()
        if dup:
            raise HTTPException(status_code=400, detail="用户名或邮箱已被注册")
        now = int(time.time())
        cur = conn.execute(
            "INSERT INTO users (username, email, password_hash, is_verified, is_banned,"
            " register_ip, register_xff, created_at) VALUES (?, ?, ?, 0, 0, ?, ?, ?)",
            (payload.username, payload.email, hash_password(payload.password),
             remote, xff, now),
        )
        user_id = cur.lastrowid
        code = f"{secrets.randbelow(900000) + 100000:06d}"
        conn.execute(
            "INSERT INTO email_codes (email, code_hash, purpose, expires_at, attempts, created_at)"
            " VALUES (?, ?, 'register', ?, 0, ?)",
            (payload.email, hashlib.sha256(code.encode()).hexdigest(), now + CODE_TTL, now),
        )
        conn.commit()
    finally:
        conn.close()
    mail_sent = send_verify_code(payload.email, code)
    return {"id": user_id, "username": payload.username, "email": payload.email,
            "verified": False, "mail_sent": mail_sent,
            "detail": "验证码已发到邮箱" if mail_sent else "本站尚未配置邮件发送, 请联系管理员核验邮箱后登录"}


@app.post("/api/auth/verify")
def verify(payload: VerifyIn):
    now = int(time.time())
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT * FROM email_codes WHERE email = ? AND purpose = 'register'"
            " ORDER BY created_at DESC LIMIT 1",
            (payload.email,),
        ).fetchone()
        if row is None or row["expires_at"] < now or row["attempts"] >= CODE_MAX_ATTEMPTS:
            raise HTTPException(status_code=400, detail="验证码错误或已过期")
        if hashlib.sha256(payload.code.encode()).hexdigest() != row["code_hash"]:
            conn.execute("UPDATE email_codes SET attempts = attempts + 1 WHERE id = ?",
                         (row["id"],))
            conn.commit()
            raise HTTPException(status_code=400, detail="验证码错误或已过期")
        conn.execute("UPDATE users SET is_verified = 1 WHERE email = ?", (payload.email,))
        conn.execute("DELETE FROM email_codes WHERE email = ?", (payload.email,))
        conn.commit()
        return {"ok": True, "detail": "邮箱验证通过, 可以登录了"}
    finally:
        conn.close()


@app.post("/api/auth/login")
def login(payload: LoginIn, request: Request):
    remote, xff = client_ips(request)
    ua = (request.headers.get("user-agent") or "")[:300]
    key = f"{remote}:{payload.username}"
    if not _hit_limit(_login_rate, key, RATE_LIMIT_WINDOW, LOGIN_LIMIT_MAX):
        raise HTTPException(status_code=429, detail="登录尝试太频繁, 请 10 分钟后再试")
    conn = get_conn()
    try:
        user = conn.execute(
            "SELECT * FROM users WHERE username = ?", (payload.username,),
        ).fetchone()
        ok = bool(user) and check_password(payload.password, user["password_hash"])
        conn.execute(
            "INSERT INTO login_logs (user_id, username_attempt, ip, xff, user_agent, success, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user["id"] if user else None, payload.username, remote, xff, ua,
             1 if ok else 0, int(time.time())),
        )
        conn.commit()
        if not ok:
            # 登录失败一律给通用提示, 不透露是用户名错还是密码错
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        if user["is_banned"]:
            raise HTTPException(status_code=403, detail="账号已被封禁")
        if not user["is_verified"]:
            raise HTTPException(status_code=403, detail="邮箱未验证, 请先完成邮箱验证")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, last_ip, last_xff, user_agent)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (hashlib.sha256(token.encode()).hexdigest(), user["id"], now,
             now + SESSION_TTL, remote, xff, ua),
        )
        conn.execute(
            "UPDATE users SET last_login_ip = ?, last_login_xff = ?, last_login_at = ? WHERE id = ?",
            (remote, xff, now, user["id"]),
        )
        conn.commit()
        return {"token": token, "username": user["username"],
                "is_admin": bool(user["is_admin"]) if "is_admin" in user.keys() else False,
                "expires_at": now + SESSION_TTL}
    finally:
        conn.close()


@app.post("/api/auth/logout")
def logout(request: Request):
    auth = request.headers.get("authorization") or ""
    if auth.startswith("Bearer "):
        conn = get_conn()
        try:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                         (hashlib.sha256(auth[7:].strip().encode()).hexdigest(),))
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    user = get_current_user(request)
    return {"id": user["id"], "username": user["username"], "email": user["email"],
            "is_verified": bool(user["is_verified"]), "created_at": user["created_at"],
            "is_admin": bool(user["is_admin"]) if "is_admin" in user.keys() else False}


# ---------- 论坛 (读公开, 写须登录) ----------
@app.get("/api/threads")
def list_threads(category: str | None = None, q: str | None = None):
    if q is not None and len(q) > 50:
        raise HTTPException(status_code=400, detail="搜索词过长")
    conn = get_conn()
    try:
        where, params = [], []
        if category:
            if category not in CATEGORIES:
                raise HTTPException(status_code=400, detail="category 不合法")
            where.append("t.category = ?")
            params.append(category)
        if q:
            esc = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append("t.title LIKE ? ESCAPE '\\'")
            params.append(f"%{esc}%")
        sql = (
            "SELECT t.*, (SELECT COUNT(*) FROM replies r WHERE r.thread_id = t.id)"
            " AS reply_count FROM threads t"
        )
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY t.created_at DESC, t.id DESC"
        rows = conn.execute(sql, params).fetchall()
        return [
            {"id": r["id"], "category": r["category"], "title": r["title"],
             "author": r["author"], "created_at": r["created_at"],
             "reply_count": r["reply_count"]}
            for r in rows
        ]
    finally:
        conn.close()


@app.get("/api/threads/{thread_id}")
def get_thread(thread_id: int):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="帖子不存在")
        replies = conn.execute(
            "SELECT id, author, content, created_at FROM replies"
            " WHERE thread_id = ? ORDER BY created_at ASC, id ASC",
            (thread_id,),
        ).fetchall()
        return {
            "id": row["id"], "category": row["category"], "title": row["title"],
            "author": row["author"], "content": row["content"],
            "created_at": row["created_at"],
            "replies": [
                {"id": r["id"], "author": r["author"], "content": r["content"],
                 "created_at": r["created_at"]} for r in replies
            ],
        }
    finally:
        conn.close()


@app.post("/api/threads", status_code=201)
def create_thread(payload: ThreadCreate, request: Request):
    user = get_current_user(request)
    check_forbidden(payload.title + "\n" + payload.content)
    check_rate_limit(request)
    remote, xff = client_ips(request)
    conn = get_conn()
    try:
        cur = conn.execute(
            "INSERT INTO threads (category, title, author, content, created_at,"
            " author_user_id, author_ip, author_xff) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (payload.category, payload.title, user["username"], payload.content,
             int(time.time()), user["id"], remote, xff),
        )
        conn.commit()
        return {"id": cur.lastrowid}
    finally:
        conn.close()


@app.post("/api/threads/{thread_id}/replies", status_code=201)
def create_reply(thread_id: int, payload: ReplyCreate, request: Request):
    user = get_current_user(request)
    check_forbidden(payload.content)
    check_rate_limit(request)
    remote, xff = client_ips(request)
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM threads WHERE id = ?", (thread_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="帖子不存在")
        cur = conn.execute(
            "INSERT INTO replies (thread_id, author, content, created_at,"
            " author_user_id, author_ip, author_xff) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (thread_id, user["username"], payload.content, int(time.time()),
             user["id"], remote, xff),
        )
        conn.commit()
        return {"id": cur.lastrowid}
    finally:
        conn.close()


@app.delete("/api/threads/{thread_id}")
def delete_thread(thread_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM threads WHERE id = ?", (thread_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="帖子不存在")
        return {"ok": True}
    finally:
        conn.close()


@app.delete("/api/replies/{reply_id}")
def delete_reply(reply_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        cur = conn.execute("DELETE FROM replies WHERE id = ?", (reply_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="回复不存在")
        return {"ok": True}
    finally:
        conn.close()


# ---------- 作业接单 (公开下单, 无需登录; 状态查询不返回联系方式) ----------
def _new_order_id(conn):
    for _ in range(10):
        oid = f"ORD-{time.strftime('%Y%m%d')}-{secrets.randbelow(9000) + 1000}"
        if conn.execute("SELECT id FROM orders WHERE id = ?", (oid,)).fetchone() is None:
            return oid
    raise HTTPException(status_code=500, detail="订单号生成失败, 请重试")


@app.post("/api/orders", status_code=201)
async def create_order(
    request: Request,
    subject: str = Form(...),
    type: str = Form(...),
    service_type: str = Form(default="课程作业"),
    delivery_format: str = Form(default=""),
    tier: str = Form(default="标准版"),
    software_version: str = Form(default=""),
    school: str = Form(default=""),
    requirements: str = Form(...),
    deadline: str = Form(default=""),
    contact: str = Form(...),
    notes: str = Form(default=""),
    words: str = Form(default=""),
    pages: str = Form(default=""),
    file: UploadFile | None = File(default=None),
):
    remote, xff = client_ips(request)
    if not _hit_limit(_order_rate, remote, ORDER_LIMIT_WINDOW, ORDER_LIMIT_MAX):
        raise HTTPException(status_code=429, detail="下单太频繁, 请 1 小时后再试")
    subject = (subject or "").strip()
    service_type = (service_type or "课程作业").strip()
    delivery_format = (delivery_format or "").strip()[:30]
    if delivery_format not in ("Word", "PPT", "Excel", "PDF", "手写拍照", "代码", "CAD图纸", "设计图", "其他"):
        raise HTTPException(status_code=400, detail="请先选择交付格式")
    tier = (tier or "标准版").strip()
    software_version = (software_version or "").strip()[:100]
    school = (school or "").strip()[:50]
    requirements = (requirements or "").strip()
    contact = (contact or "").strip()
    notes = (notes or "").strip()
    deadline = (deadline or "").strip()
    words = max(0, int(words) if str(words or "").strip().lstrip("-").isdigit() else 0)
    pages = max(0, int(pages) if str(pages or "").strip().lstrip("-").isdigit() else 0)
    if not (2 <= len(subject) <= 50):
        raise HTTPException(status_code=400, detail="科目需 2-50 字")
    if type not in ORDER_TYPES:
        raise HTTPException(status_code=400, detail="类型不合法")
    if service_type not in ORDER_SERVICE_TYPES:
        raise HTTPException(status_code=400, detail="作业类型不合法")
    if tier not in ORDER_TIERS:
        raise HTTPException(status_code=400, detail="服务档位不合法")
    # 接单关键词拦截 (与前端 orders.html 一致, 查科目 + 具体要求): 命中即不接。
    _order_text = subject + "\n" + requirements
    for _w in ORDER_BLOCKED_WORDS:
        if _w in _order_text:
            raise HTTPException(status_code=400, detail="这类订单不接")
    if len(requirements) < 20:
        raise HTTPException(status_code=400, detail="具体要求请写够 20 字以上, 写清要做什么、做到什么程度")
    if requirements in ORDER_VAGUE_PHRASES:
        raise HTTPException(status_code=400, detail="要求太含糊, 请写清具体内容再下单")
    if deadline:
        try:
            time.strptime(deadline, "%Y-%m-%dT%H:%M")
        except ValueError:
            raise HTTPException(status_code=400, detail="截止时间格式不对")
    if not (5 <= len(contact) <= 100):
        raise HTTPException(status_code=400, detail="联系方式需 5-100 字")
    # 联系方式格式校验: 手机号 / 邮箱 / 微信号 / QQ 号, 四种之一才收。
    _contact_ok = (
        re.fullmatch(r"1\d{10}", contact)
        or re.fullmatch(r"[\w.\-]+@[\w.\-]+\.\w+", contact)
        or re.fullmatch(r"[a-zA-Z][\w\-]{5,19}", contact)
        or re.fullmatch(r"[1-9]\d{4,11}", contact)
    )
    if not _contact_ok:
        raise HTTPException(status_code=400, detail="联系方式格式不对, 请填手机号、微信号、QQ 号或邮箱")
    check_forbidden(requirements + "\n" + notes)
    # 文件改为选填 (2026-12-03 整改): 没文件可传的单 (纯文字要求) 也能下,
    # 要求已强制 20 字以上; 有文件才校验类型与大小。
    content = b""
    ext = ""
    if file is not None and file.filename:
        ext = Path(file.filename).suffix.lower()
        if ext not in ORDER_FILE_EXTS:
            raise HTTPException(status_code=400, detail=f"不支持的文件类型 {ext}")
        content = await file.read()
        if len(content) == 0:
            raise HTTPException(status_code=400, detail="上传的文件是空的")
        if len(content) > ORDER_MAX_FILE_BYTES:
            raise HTTPException(status_code=400, detail="单个文件不能超过 50MB")
    now = int(time.time())
    ORDER_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        oid = _new_order_id(conn)
        # 同校同题防撞 (2026-12-03 用户定): 同一所学校 + 同作业类型 + 同科目,
        # 已有未拒单时记 collision_note, 只进管理后台, 不向客户暴露对方订单。
        # 处理原则: 一单一卖, 第二单重新做、做得不一样, 绝不把同一份成品卖两次。
        collision_note = ""
        if school:
            _dup = conn.execute(
                "SELECT id FROM orders WHERE school = ? AND service_type = ?"
                " AND subject = ? AND status != 'rejected' ORDER BY created_at DESC LIMIT 1",
                (school, service_type, subject),
            ).fetchone()
            if _dup is not None:
                collision_note = (
                    f"同校同题提醒: 已有订单 {_dup['id']} ({school}/{service_type}/{subject}),"
                    " 本单须重新做、做得不一样, 同一份成品绝不卖两次。"
                )
        if content:
            safe_name = f"{oid}_1{ext}"
            (ORDER_UPLOAD_DIR / safe_name).write_bytes(content)
        conn.execute(
            "INSERT INTO orders (id, subject, type, service_type, tier, software_version,"
            " school, total_amount, deposit_amount, balance_amount, collision_note,"
            " requirements, deadline, contact, delivery_format,"
            " notes, status, revision_count, price_note, ip, xff, created_at, updated_at,"
            " words, pages)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, 0, ?, ?, ?, ?, ?, ?, 'pending_clarify', 0, '', ?, ?, ?, ?, ?, ?)",
            (oid, subject, type, service_type, tier, software_version, school, collision_note,
             requirements, deadline, contact, delivery_format, notes, remote, xff, now, now, words, pages),
        )
        if content:
            conn.execute(
                "INSERT INTO order_files (order_id, stored_name, original_name, size, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (oid, safe_name, Path(file.filename).name[:100], len(content), now),
            )
        conn.execute(
            "INSERT INTO order_events (order_id, status, note, created_at)"
            " VALUES (?, 'pending_clarify', '订单已提交, 待问清要求', ?)",
            (oid, now),
        )
        conn.commit()
        return {"order_id": oid, "status": "pending_clarify",
                "status_label": ORDER_STATUS_LABEL["pending_clarify"],
                "revision_count": 0, "created_at": now}
    finally:
        conn.close()


@app.get("/api/orders/{order_id}")
def get_order(order_id: str):
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        files = conn.execute(
            "SELECT original_name, size, created_at FROM order_files"
            " WHERE order_id = ? AND kind = 'requirement' ORDER BY id ASC",
            (order_id,),
        ).fetchall()
        deliverables = conn.execute(
            "SELECT stored_name, original_name, size, created_at FROM order_files"
            " WHERE order_id = ? AND kind = 'deliverable' ORDER BY id ASC",
            (order_id,),
        ).fetchall()
        events = conn.execute(
            "SELECT status, note, created_at FROM order_events"
            " WHERE order_id = ? ORDER BY created_at ASC, id ASC",
            (order_id,),
        ).fetchall()
        return {
            "order_id": row["id"], "subject": row["subject"], "type": row["type"],
            "service_type": row["service_type"] if "service_type" in row.keys() else "课程作业",
            "tier": row["tier"] if "tier" in row.keys() else "标准版",
            "software_version": row["software_version"] if "software_version" in row.keys() else "",
            "requirements": row["requirements"], "deadline": row["deadline"],
            "notes": row["notes"], "status": row["status"],
            "status_label": ORDER_STATUS_LABEL.get(row["status"], row["status"]),
            "school": row["school"] if "school" in row.keys() else "",
            "total_amount": row["total_amount"] if "total_amount" in row.keys() else 0,
            "deposit_amount": row["deposit_amount"] if "deposit_amount" in row.keys() else 0,
            "balance_amount": row["balance_amount"] if "balance_amount" in row.keys() else 0,
            "deposit_paid_at": row["deposit_paid_at"] if "deposit_paid_at" in row.keys() else 0,
            "final_paid_at": row["final_paid_at"] if "final_paid_at" in row.keys() else 0,
            "sample_delivered_at": row["sample_delivered_at"] if "sample_delivered_at" in row.keys() else 0,
            "revision_count": row["revision_count"],
            "price_note": row["price_note"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
            "files": [{"name": f["original_name"], "size": f["size"],
                       "created_at": f["created_at"]} for f in files],
            "deliverables": [{"name": d["original_name"], "size": d["size"],
                              "created_at": d["created_at"],
                              "url": f"/api/orders/{order_id}/deliverables/{d['stored_name']}"}
                             for d in deliverables],
            "events": [{"status": e["status"], "note": e["note"],
                        "created_at": e["created_at"]} for e in events],
        }
    finally:
        conn.close()


@app.post("/api/admin/orders/{order_id}/deliverable", status_code=201)
async def admin_upload_deliverable(order_id: str, request: Request,
                                   x_admin_token: str | None = Header(default=None),
                                   file: UploadFile = File(...)):
    """管理后台上传成品文件 (2026-12-05 成品交付): 管理员把做好的成品 (初稿/终稿)
    挂到订单上, 客户查进度时可直接下载, 不再经站长手动转发.
    文件存 order_uploads/{oid}_d{N}{ext}, order_files 记 kind='deliverable';
    上传后订单自动改为 sample_ready (小样已出) 并打时间戳, 记一条 order_events.
    只认管理员 (X-Admin-Token 或管理员会话)."""
    require_admin(request, x_admin_token)
    if not file or not file.filename:
        raise HTTPException(status_code=400, detail="请选一个成品文件")
    ext = Path(file.filename).suffix.lower()
    if ext not in ORDER_FILE_EXTS:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型 {ext}")
    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="上传的文件是空的")
    if len(content) > ORDER_MAX_FILE_BYTES:
        raise HTTPException(status_code=400, detail="单个文件不能超过 50MB")
    now = int(time.time())
    ORDER_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        n = conn.execute(
            "SELECT COUNT(*) FROM order_files WHERE order_id = ? AND kind = 'deliverable'",
            (order_id,)).fetchone()[0]
        safe_name = f"{order_id}_d{n + 1}{ext}"
        (ORDER_UPLOAD_DIR / safe_name).write_bytes(content)
        conn.execute(
            "INSERT INTO order_files (order_id, stored_name, original_name, size, created_at, kind)"
            " VALUES (?, ?, ?, ?, ?, 'deliverable')",
            (order_id, safe_name, Path(file.filename).name[:100], len(content), now),
        )
        conn.execute(
            "UPDATE orders SET status = 'sample_ready', sample_delivered_at = ?, updated_at = ?"
            " WHERE id = ?", (now, now, order_id),
        )
        conn.execute(
            "INSERT INTO order_events (order_id, status, note, created_at)"
            " VALUES (?, 'sample_ready', ?, ?)",
            (order_id, f"成品已上传: {Path(file.filename).name[:100]}", now),
        )
        conn.commit()
        return {"order_id": order_id, "stored_name": safe_name,
                "original_name": Path(file.filename).name[:100],
                "size": len(content), "status": "sample_ready",
                "status_label": ORDER_STATUS_LABEL["sample_ready"],
                "url": f"/api/orders/{order_id}/deliverables/{safe_name}"}
    finally:
        conn.close()


@app.get("/api/orders/{order_id}/deliverables/{stored_name}")
def download_deliverable(order_id: str, stored_name: str, v: str | None = None):
    """客户下载成品文件: 订单号 + 下单联系方式后四位双重凭证 (2026-12-05 加严).
    只放行 kind='deliverable' 的文件, 要求文件不许含路径分隔符、必须属于该订单."""
    if "/" in stored_name or "\\" in stored_name or ".." in stored_name:
        raise HTTPException(status_code=400, detail="文件名不合法")
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT original_name, size FROM order_files"
            " WHERE order_id = ? AND stored_name = ? AND kind = 'deliverable'",
            (order_id, stored_name)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="成品文件不存在")
        orow = conn.execute("SELECT contact FROM orders WHERE id = ?", (order_id,)).fetchone()
        if orow is not None:
            # 校验码取订单联系方式 + 该单全部反馈联系方式的后四位 (2026-12-05 补: 客户可能用另一手机号反馈, 两号都要能下)
            suffixes = {_contact_suffix(orow["contact"])}
            for frow in conn.execute(
                    "SELECT contact FROM order_feedback WHERE order_id = ?", (order_id,)):
                suffixes.add(_contact_suffix(frow["contact"]))
            suffixes.discard("")
            if suffixes:
                got = (v or "").strip().lower()
                if not got or got not in {s.lower() for s in suffixes}:
                    raise HTTPException(status_code=403, detail="校验码不对, 请输入下单时留的联系方式后四位")
        path = ORDER_UPLOAD_DIR / stored_name
        if not path.is_file():
            raise HTTPException(status_code=404, detail="成品文件不存在")
        return FileResponse(path, filename=row["original_name"],
                            media_type="application/octet-stream")
    finally:
        conn.close()


@app.post("/api/orders/{order_id}/feedback", status_code=201)
async def submit_feedback(order_id: str, request: Request):
    """客户反馈 (客服/售后入口): 凭订单号提交问题与反馈, 只进管理后台, 不公开.
    同一 IP 1 小时最多 5 条; 内容 10-1000 字; 类别须在清单内。"""
    remote, xff = client_ips(request)
    if not _hit_limit(_feedback_rate, remote, 3600, 5):
        raise HTTPException(status_code=429, detail="反馈太频繁, 请 1 小时后再试")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体需为 JSON")
    category = (body.get("category") or "").strip()
    content = (body.get("content") or "").strip()
    contact = (body.get("contact") or "").strip()[:100]
    if category not in ORDER_FEEDBACK_CATEGORIES:
        raise HTTPException(status_code=400, detail="反馈类别不合法")
    if not (10 <= len(content) <= 1000):
        raise HTTPException(status_code=400, detail="反馈内容需 10-1000 字, 写清遇到的问题")
    check_forbidden(content)
    now = int(time.time())
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在, 请核对订单号")
        cur = conn.execute(
            "INSERT INTO order_feedback (order_id, category, content, contact,"
            " status, response, created_at, updated_at) VALUES (?, ?, ?, ?, 'open', '', ?, ?)",
            (order_id, category, content, contact, now, now),
        )
        conn.commit()
        return {"feedback_id": cur.lastrowid, "order_id": order_id,
                "status": "open", "status_label": "待处理", "created_at": now}
    finally:
        conn.close()


# ---------- 付款密钥 (2026-12-05 微信自动卖密钥) ----------
# 密钥按单现生成、金额与应付分毫不差: 客户在微信上按应付金额付款 (备注订单号),
# 拿到密钥后在订单页兑换, 兑换成功即把定金/尾款标已付。金额必须精确相等, 无容差。
_KEY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # 去掉 0/O/1/I/L, 防看错


def _gen_payment_key() -> str:
    groups = ["".join(secrets.choice(_KEY_ALPHABET) for _ in range(4)) for _ in range(4)]
    return "KEY-" + "-".join(groups)


def _outstanding_due(row):
    """返回当前待付的 (kind, amount_cents): 定金优先, 定金已付再看尾款; 无待付返回 None."""
    if not row["deposit_paid_at"] and row["deposit_amount"] > 0:
        return ("deposit", row["deposit_amount"])
    if not row["final_paid_at"] and row["balance_amount"] > 0:
        return ("balance", row["balance_amount"])
    return None


@app.post("/api/admin/orders/{order_id}/key", status_code=201)
async def admin_create_payment_key(order_id: str, request: Request,
                                   x_admin_token: str | None = Header(default=None)):
    """管理员按单生成付款密钥 (微信卖密钥用): 金额取该单定金/尾款的精确应付额.
    同一 (订单, 定金/尾款) 同一时间只留一把未用密钥, 已有就直接返回那把, 不重复生成.
    金额为 0 (免费单) 或该笔已付清时返回 400."""
    require_admin(request, x_admin_token)
    try:
        body = await request.json()
    except Exception:
        body = {}
    kind = (body.get("kind") or "deposit").strip()
    if kind not in ("deposit", "balance"):
        raise HTTPException(status_code=400, detail="kind 须为 deposit 或 balance")
    now = int(time.time())
    conn = get_conn()
    try:
        row = conn.execute(
            "SELECT id, status, deposit_amount, balance_amount, deposit_paid_at, final_paid_at"
            " FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        if row["status"] in ("done", "rejected"):
            raise HTTPException(status_code=400, detail="订单已结束, 不能再生成密钥")
        if kind == "deposit":
            if row["deposit_paid_at"]:
                raise HTTPException(status_code=400, detail="定金已付清, 无需生成密钥")
            amount = row["deposit_amount"]
        else:
            if row["final_paid_at"]:
                raise HTTPException(status_code=400, detail="尾款已付清, 无需生成密钥")
            amount = row["balance_amount"]
        if amount <= 0:
            raise HTTPException(status_code=400, detail="该笔款项金额为 0, 无需付款")
        ex = conn.execute(
            "SELECT key FROM payment_keys WHERE order_id = ? AND kind = ? AND status = 'unused'"
            " ORDER BY id ASC LIMIT 1", (order_id, kind)).fetchone()
        if ex is not None:
            return {"key": ex["key"], "amount_cents": amount, "order_id": order_id,
                    "kind": kind, "reused": True}
        for _ in range(10):
            key = _gen_payment_key()
            try:
                conn.execute(
                    "INSERT INTO payment_keys (key, order_id, amount_cents, kind, status, created_at)"
                    " VALUES (?, ?, ?, ?, 'unused', ?)",
                    (key, order_id, amount, kind, now))
                conn.commit()
                return {"key": key, "amount_cents": amount, "order_id": order_id,
                        "kind": kind, "reused": False}
            except sqlite3.IntegrityError:
                continue
        raise HTTPException(status_code=500, detail="密钥生成失败, 请重试")
    finally:
        conn.close()


@app.get("/api/admin/orders/{order_id}/keys")
def admin_list_payment_keys(order_id: str, request: Request,
                            x_admin_token: str | None = Header(default=None)):
    """管理员查看某单的全部密钥 (发给客户用)."""
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        rows = conn.execute(
            "SELECT key, amount_cents, kind, status, created_at, used_at"
            " FROM payment_keys WHERE order_id = ? ORDER BY id ASC",
            (order_id,)).fetchall()
        return {"order_id": order_id, "keys": [
            {"key": r["key"], "amount_cents": r["amount_cents"], "kind": r["kind"],
             "status": r["status"], "created_at": r["created_at"], "used_at": r["used_at"]}
            for r in rows]}
    finally:
        conn.close()


@app.post("/api/orders/{order_id}/redeem")
async def redeem_payment_key(order_id: str, request: Request):
    """客户用密钥兑换付款 (公开接口, 不用登录, 密钥本身就是凭证).
    校验: 密钥存在、未用过、属于该订单、种类与当前待付款项一致、金额与应付分毫不差.
    成功后按现有付款流转标已付: 定金 -> deposit_paid (打 deposit_paid_at),
    尾款 -> balance_paid (打 final_paid_at), 并记一条 order_events."""
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体需为 JSON")
    key = (body.get("key") or "").strip().upper()
    if not key:
        raise HTTPException(status_code=400, detail="请输入密钥")
    now = int(time.time())
    conn = get_conn()
    try:
        krow = conn.execute(
            "SELECT key, order_id, amount_cents, kind, status FROM payment_keys"
            " WHERE key = ?", (key,)).fetchone()
        if krow is None:
            raise HTTPException(status_code=400, detail="密钥不存在, 请核对后重试")
        if krow["order_id"] != order_id:
            raise HTTPException(status_code=400, detail="该密钥不属于此订单")
        if krow["status"] != "unused":
            raise HTTPException(status_code=400, detail="该密钥已使用或已作废")
        orow = conn.execute(
            "SELECT id, status, deposit_amount, balance_amount, deposit_paid_at, final_paid_at"
            " FROM orders WHERE id = ?", (order_id,)).fetchone()
        if orow is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        if orow["status"] in ("done", "rejected"):
            raise HTTPException(status_code=400, detail="订单已结束, 无法兑换")
        due = _outstanding_due(orow)
        if due is None:
            raise HTTPException(status_code=400, detail="该订单当前无待付款项")
        due_kind, due_amount = due
        kind_label = {"deposit": "定金", "balance": "尾款"}[due_kind]
        if krow["kind"] != due_kind:
            raise HTTPException(
                status_code=400,
                detail=f"该密钥用于{'定金' if krow['kind'] == 'deposit' else '尾款'},"
                       f"当前待付的是{kind_label}, 请用对应的密钥")
        if krow["amount_cents"] != due_amount:
            raise HTTPException(status_code=400, detail="密钥金额与应付金额不符, 无法兑换")
        conn.execute(
            "UPDATE payment_keys SET status = 'used', used_at = ?, used_by_order = ?"
            " WHERE key = ?", (now, order_id, key))
        if due_kind == "deposit":
            new_status = "deposit_paid"
            conn.execute(
                "UPDATE orders SET status = ?, deposit_paid_at = ?, updated_at = ? WHERE id = ?",
                (new_status, now, now, order_id))
        else:
            new_status = "balance_paid"
            conn.execute(
                "UPDATE orders SET status = ?, final_paid_at = ?, updated_at = ? WHERE id = ?",
                (new_status, now, now, order_id))
        conn.execute(
            "INSERT INTO order_events (order_id, status, note, created_at) VALUES (?, ?, ?, ?)",
            (order_id, new_status, f"密钥兑换已付{kind_label} ¥{due_amount / 100:.2f}", now))
        conn.commit()
        return {"status": "ok", "kind": due_kind, "amount_cents": due_amount,
                "order_status": new_status,
                "status_label": ORDER_STATUS_LABEL.get(new_status, new_status)}
    finally:
        conn.close()


# ---------- 管理后台 (只认 X-Admin-Token) ----------
def _user_public(row):
    return {"id": row["id"], "username": row["username"], "email": row["email"],
            "is_verified": bool(row["is_verified"]), "is_banned": bool(row["is_banned"]),
            "is_admin": bool(row["is_admin"]) if "is_admin" in row.keys() else False,
            "register_ip": row["register_ip"], "register_xff": row["register_xff"],
            "last_login_ip": row["last_login_ip"], "last_login_xff": row["last_login_xff"],
            "last_login_at": row["last_login_at"], "created_at": row["created_at"]}


@app.get("/api/admin/users")
def admin_users(request: Request, search: str | None = None, limit: int = 50,
                x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    limit = max(1, min(limit, 200))
    conn = get_conn()
    try:
        if search:
            like = f"%{search.replace('%', '').replace('_', '')}%"
            rows = conn.execute(
                "SELECT u.*, (SELECT COUNT(*) FROM threads t WHERE t.author_user_id = u.id) AS thread_count,"
                " (SELECT COUNT(*) FROM replies r WHERE r.author_user_id = u.id) AS reply_count"
                " FROM users u WHERE u.username LIKE ? OR u.email LIKE ? OR u.register_ip LIKE ?"
                " OR u.last_login_ip LIKE ? ORDER BY u.created_at DESC LIMIT ?",
                (like, like, like, like, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT u.*, (SELECT COUNT(*) FROM threads t WHERE t.author_user_id = u.id) AS thread_count,"
                " (SELECT COUNT(*) FROM replies r WHERE r.author_user_id = u.id) AS reply_count"
                " FROM users u ORDER BY u.created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            d = _user_public(r)
            d["thread_count"] = r["thread_count"]
            d["reply_count"] = r["reply_count"]
            out.append(d)
        return out
    finally:
        conn.close()


@app.get("/api/admin/orders")
def admin_orders(request: Request, status: str | None = None, since: int | None = None, limit: int = 50,
                 x_admin_token: str | None = Header(default=None)):
    """管理后台订单列表 (新单巡查用): 按创建时间倒序; status 过滤状态, since 只返回 created_at 大于该时间戳的单."""
    require_admin(request, x_admin_token)
    limit = max(1, min(limit, 200))
    conn = get_conn()
    try:
        q = "SELECT id, subject, type, service_type, tier, software_version, school, total_amount, deposit_amount, balance_amount, deposit_paid_at, final_paid_at, sample_delivered_at, collision_note, requirements, deadline, contact, notes, status, revision_count, price_note, created_at, updated_at, words, pages, (SELECT COUNT(*) FROM order_files WHERE order_id = orders.id) AS file_count, (SELECT original_name FROM order_files WHERE order_id = orders.id ORDER BY id ASC LIMIT 1) AS file_name FROM orders"
        conds = []
        args: list = []
        if status:
            conds.append("status = ?")
            args.append(status)
        if since:
            conds.append("created_at > ?")
            args.append(since)
        if conds:
            q += " WHERE " + " AND ".join(conds)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        rows = conn.execute(q, args).fetchall()
        return [{"order_id": r["id"], "subject": r["subject"], "type": r["type"],
                 "service_type": r["service_type"] if "service_type" in r.keys() else "课程作业",
                 "tier": r["tier"] if "tier" in r.keys() else "标准版",
                 "software_version": r["software_version"] if "software_version" in r.keys() else "",
                 "school": r["school"] if "school" in r.keys() else "",
                 "total_amount": r["total_amount"] if "total_amount" in r.keys() else 0,
                 "deposit_amount": r["deposit_amount"] if "deposit_amount" in r.keys() else 0,
                 "balance_amount": r["balance_amount"] if "balance_amount" in r.keys() else 0,
                 "deposit_paid_at": r["deposit_paid_at"] if "deposit_paid_at" in r.keys() else 0,
                 "final_paid_at": r["final_paid_at"] if "final_paid_at" in r.keys() else 0,
                 "sample_delivered_at": r["sample_delivered_at"] if "sample_delivered_at" in r.keys() else 0,
                 "collision_note": r["collision_note"] if "collision_note" in r.keys() else "",
                 "requirements": r["requirements"], "deadline": r["deadline"],
                 "contact": r["contact"], "notes": r["notes"], "status": r["status"],
                 "status_label": ORDER_STATUS_LABEL.get(r["status"], r["status"]),
                 "revision_count": r["revision_count"], "price_note": r["price_note"],
                 "created_at": r["created_at"], "updated_at": r["updated_at"],
                 "words": r["words"] if "words" in r.keys() else 0,
                 "pages": r["pages"] if "pages" in r.keys() else 0,
                 "file_count": r["file_count"] if "file_count" in r.keys() else 0,
                 "file_name": r["file_name"] if "file_name" in r.keys() else None}
                for r in rows]
    finally:
        conn.close()


@app.post("/api/admin/orders/{order_id}/status")
async def admin_update_order(order_id: str, request: Request,
                             x_admin_token: str | None = Header(default=None)):
    """管理后台改订单状态与金额 (报价/定金/尾款流转用): 只认 X-Admin-Token.
    金额单位为分; status 必须在 ORDER_STATUSES 内; 改动记一条 order_events,
    客户查进度时能看到状态变化 (note 由管理员写, 别写内部信息).
    不带 status 只带 note 时为纯备注: 只记一条事件, 不改状态、不打时间戳
    (供付款监听发密钥备注用, 避免备注回写把已付状态打回去)."""
    require_admin(request, x_admin_token)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体需为 JSON")
    status = (body.get("status") or "").strip()
    note = (body.get("note") or "").strip()[:200]
    total = body.get("total_amount")
    deposit = body.get("deposit_amount")
    balance = body.get("balance_amount")
    for _v in (total, deposit, balance):
        if _v is not None and (not isinstance(_v, int) or _v < 0):
            raise HTTPException(status_code=400, detail="金额需为大于等于 0 的整数 (单位: 分)")
    now = int(time.time())
    conn = get_conn()
    try:
        row = conn.execute("SELECT id, status FROM orders WHERE id = ?", (order_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="订单不存在")
        if not status:
            # Note-only post: add a timeline event WITHOUT touching the order
            # status or any paid timestamp. The payment monitor uses this so
            # a key note can never regress the order (e.g. a customer
            # redeeming between the monitor's status read and its note post
            # used to flip a paid order back to pending).
            if not note:
                raise HTTPException(status_code=400, detail="只发备注时 note 不能为空")
            conn.execute(
                "INSERT INTO order_events (order_id, status, note, created_at) VALUES (?, ?, ?, ?)",
                (order_id, row["status"], note, now),
            )
            conn.commit()
            return {"order_id": order_id, "status": row["status"],
                    "status_label": ORDER_STATUS_LABEL.get(row["status"], row["status"]),
                    "note_only": True}
        if status not in ORDER_STATUSES:
            raise HTTPException(status_code=400, detail="状态不合法")
        _sets = ["status = ?", "updated_at = ?"]
        _args: list = [status, now]
        # 状态流转自动打时间戳 (后端改动清单第 3 项): 定金到账/尾款到账/小样交付
        if status == "deposit_paid":
            _sets.append("deposit_paid_at = ?")
            _args.append(now)
        if status == "balance_paid":
            _sets.append("final_paid_at = ?")
            _args.append(now)
        if status == "sample_ready":
            _sets.append("sample_delivered_at = ?")
            _args.append(now)
        if total is not None:
            _sets.append("total_amount = ?")
            _args.append(total)
        if deposit is not None:
            _sets.append("deposit_amount = ?")
            _args.append(deposit)
        if balance is not None:
            _sets.append("balance_amount = ?")
            _args.append(balance)
        _args.append(order_id)
        conn.execute(f"UPDATE orders SET {', '.join(_sets)} WHERE id = ?", _args)
        conn.execute(
            "INSERT INTO order_events (order_id, status, note, created_at) VALUES (?, ?, ?, ?)",
            (order_id, status, note or f"状态改为{ORDER_STATUS_LABEL.get(status, status)}", now),
        )
        conn.commit()
        return {"order_id": order_id, "status": status,
                "status_label": ORDER_STATUS_LABEL.get(status, status)}
    finally:
        conn.close()


@app.get("/api/admin/feedback")
def admin_feedback(request: Request, status: str | None = None, limit: int = 50,
                   x_admin_token: str | None = Header(default=None)):
    """管理后台反馈列表 (客服/售后): 按创建时间倒序; status 过滤 open/handling/resolved."""
    require_admin(request, x_admin_token)
    limit = max(1, min(limit, 200))
    conn = get_conn()
    try:
        q = "SELECT * FROM order_feedback"
        args: list = []
        if status:
            q += " WHERE status = ?"
            args.append(status)
        q += " ORDER BY created_at DESC LIMIT ?"
        args.append(limit)
        rows = conn.execute(q, args).fetchall()
        return [{"feedback_id": r["id"], "order_id": r["order_id"],
                 "category": r["category"], "content": r["content"],
                 "contact": r["contact"], "status": r["status"],
                 "status_label": ORDER_FEEDBACK_LABEL.get(r["status"], r["status"]),
                 "response": r["response"], "created_at": r["created_at"],
                 "updated_at": r["updated_at"]} for r in rows]
    finally:
        conn.close()


@app.post("/api/admin/feedback/{feedback_id}/resolve")
async def admin_resolve_feedback(feedback_id: int, request: Request,
                                 x_admin_token: str | None = Header(default=None)):
    """管理后台处理反馈: 改状态 (handling/resolved) + 写处理记录.
    处理记录只在管理后台可见; 实际答复走客户留的联系方式 (微信/邮箱) 回过去。"""
    require_admin(request, x_admin_token)
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="请求体需为 JSON")
    status = (body.get("status") or "").strip()
    if status not in ORDER_FEEDBACK_STATUSES:
        raise HTTPException(status_code=400, detail="状态不合法")
    response = (body.get("response") or "").strip()[:1000]
    now = int(time.time())
    conn = get_conn()
    try:
        row = conn.execute("SELECT id FROM order_feedback WHERE id = ?", (feedback_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="反馈不存在")
        conn.execute(
            "UPDATE order_feedback SET status = ?, response = ?, updated_at = ? WHERE id = ?",
            (status, response, now, feedback_id),
        )
        conn.commit()
        return {"feedback_id": feedback_id, "status": status,
                "status_label": ORDER_FEEDBACK_LABEL.get(status, status)}
    finally:
        conn.close()


@app.get("/api/admin/users/{user_id}")
def admin_user_detail(user_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if user is None:
            raise HTTPException(status_code=404, detail="用户不存在")
        logins = conn.execute(
            "SELECT ip, xff, user_agent, success, created_at FROM login_logs"
            " WHERE user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        threads = conn.execute(
            "SELECT id, category, title, author_ip, author_xff, created_at FROM threads"
            " WHERE author_user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        replies = conn.execute(
            "SELECT id, thread_id, author_ip, author_xff, created_at FROM replies"
            " WHERE author_user_id = ? ORDER BY created_at DESC LIMIT 20",
            (user_id,),
        ).fetchall()
        d = _user_public(user)
        d["login_logs"] = [dict(r) for r in logins]
        d["threads"] = [dict(r) for r in threads]
        d["replies"] = [dict(r) for r in replies]
        return d
    finally:
        conn.close()


@app.post("/api/admin/users/{user_id}/ban")
def admin_ban(user_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        cur = conn.execute("UPDATE users SET is_banned = 1 WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="用户不存在")
        return {"ok": True, "detail": "已封禁, 该用户会话已全部失效"}
    finally:
        conn.close()


@app.post("/api/admin/users/{user_id}/unban")
def admin_unban(user_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        cur = conn.execute("UPDATE users SET is_banned = 0 WHERE id = ?", (user_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="用户不存在")
        return {"ok": True}
    finally:
        conn.close()


@app.post("/api/admin/users/{user_id}/verify")
def admin_verify_user(user_id: int, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    conn = get_conn()
    try:
        cur = conn.execute("UPDATE users SET is_verified = 1 WHERE id = ?", (user_id,))
        conn.commit()
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="用户不存在")
        return {"ok": True, "detail": "已由管理员核验通过"}
    finally:
        conn.close()


@app.get("/api/admin/by-ip")
def admin_by_ip(ip: str, request: Request, x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    if not ip or len(ip) > 45:
        raise HTTPException(status_code=400, detail="IP 不合法")
    conn = get_conn()
    try:
        users = conn.execute(
            "SELECT * FROM users WHERE register_ip = ? OR last_login_ip = ? OR register_xff = ? OR last_login_xff = ?",
            (ip, ip, ip, ip),
        ).fetchall()
        threads = conn.execute(
            "SELECT id, category, title, author, author_user_id, created_at FROM threads"
            " WHERE author_ip = ? OR author_xff = ? ORDER BY created_at DESC LIMIT 50",
            (ip, ip),
        ).fetchall()
        replies = conn.execute(
            "SELECT id, thread_id, author, author_user_id, created_at FROM replies"
            " WHERE author_ip = ? OR author_xff = ? ORDER BY created_at DESC LIMIT 50",
            (ip, ip),
        ).fetchall()
        logins = conn.execute(
            "SELECT user_id, username_attempt, ip, xff, success, created_at FROM login_logs"
            " WHERE ip = ? OR xff = ? ORDER BY created_at DESC LIMIT 50",
            (ip, ip),
        ).fetchall()
        access = conn.execute(
            "SELECT method, path, status, user_id, user_agent, created_at FROM access_logs"
            " WHERE ip = ? OR xff = ? ORDER BY created_at DESC LIMIT 100",
            (ip, ip),
        ).fetchall()
        return {"ip": ip,
                "users": [_user_public(u) for u in users],
                "threads": [dict(r) for r in threads],
                "replies": [dict(r) for r in replies],
                "login_logs": [dict(r) for r in logins],
                "access_logs": [dict(r) for r in access]}
    finally:
        conn.close()


@app.get("/api/admin/access-logs")
def admin_access_logs(request: Request, ip: str | None = None, user_id: int | None = None,
                      ua: str | None = None, ai_only: int = 0, limit: int = 100,
                      x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    limit = max(1, min(limit, 200))
    where, params = [], []
    if ip:
        where.append("(ip = ? OR xff = ?)")
        params += [ip, ip]
    if user_id is not None:
        where.append("user_id = ?")
        params.append(user_id)
    if ua:
        where.append("user_agent LIKE ?")
        params.append(f"%{ua.replace('%', '')}%")
    if ai_only:
        where.append("is_ai_crawler = 1")
    sql = ("SELECT id, ip, xff, user_agent, method, path, status, user_id,"
           " is_ai_crawler, crawler_name, created_at FROM access_logs")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)
    conn = get_conn()
    try:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/admin/crawler-logs")
def admin_crawler_logs(request: Request, limit: int = 100,
                       x_admin_token: str | None = Header(default=None)):
    require_admin(request, x_admin_token)
    limit = max(1, min(limit, 200))
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT id, ip, xff, user_agent, method, path, status, user_id,"
            " crawler_name, created_at FROM access_logs WHERE is_ai_crawler = 1"
            " ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()
