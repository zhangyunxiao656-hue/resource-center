#!/usr/bin/env python3
"""免费资源中心 - 每日资源核对脚本.

每天跑一次 (cron 04:00, 见 scripts/install.sh 装的 crontab):
1. 核对 data/servers.json、models.json、tools.json、tutorials.json 里的每一条:
   有 link/url 的去官网/公开页面 GET 一次, 按状态分类:
     ok(2xx/3xx) / blocked(403/429 等机器人墙, 不算失效) / fail(404/410/5xx/DNS/超时)
   fail 连续出现两次才下线 (第一次只标"待核实"), 避免单次网络抖动误杀.
   超时/DNS失败/网络不可达属于"测不准", 不计失效、只标待核实 (腾讯云出口到
   国际站点常抖动, 2026-12-02 实测 5 条超时在第二出口全是 200, 不能据此下线).
   下线映射: servers -> 已停用; models -> 已下架; tools -> 已停用; tutorials -> 只记录, 不改.
2. 复查个人信息: 全量扫描 data/*.json、web/*、data/forum_seed.json, 命中
   邮箱/手机号/实例 ID/用户名/IP(本站公开 IP 除外)/IndexNow key 文件除外,
   命中则报告并 exit 2, 不自动改数据 (等人看).
3. 检查本站: 首页 / sitemap.xml / robots.txt / api/health 本机可达.
4. 写报告到 scripts/logs/daily_check_YYYY-MM-DD.log; 改了状态的条目记 updated=今天.

只用标准库. 在腾讯云上跑: RP_ROOT 默认 /home/ubuntu/resource-platform.
"""
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

ROOT = Path(os.environ.get("RP_ROOT", "/home/ubuntu/resource-platform"))
DATA = ROOT / "data"
SCRIPTS = ROOT / "scripts"
STATE_FILE = SCRIPTS / "state" / "check_state.json"
LOG_DIR = SCRIPTS / "logs"
TODAY = date.today().isoformat()
SITE_IP = "129.204.38.174"

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ResourceCenter-DailyCheck/1.0"}

# PII 正则 (邮箱/手机号/实例 ID/疑似用户名/内网 IP; 本站公开 IP 白名单)
PII_PATTERNS = [
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("instance-id", re.compile(r"(?:lhins-|dsw-|m_)[a-z0-9]{6,}")),
    ("username", re.compile(r"zhangyunxiao", re.I)),
    ("private-ip", re.compile(r"(?:10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|100\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)")),
]
KEY_FILE_RE = re.compile(r"^[0-9a-f]{32}\.txt$")

STATUS_DOWN = {"servers": "已停用", "models": "已下架", "tools": "已停用"}
STATUS_CHECK = {"servers": "待核实", "models": "待核实", "tools": "待核实"}


def fetch(url, timeout=12):
    """返回 (kind, code_or_err, free_mention).
    kind in ok/blocked/fail/timeout:
      ok      2xx/3xx
      blocked 403/429/406/418/503 (机器人墙/限流, 不算失效)
      fail    404/410/5xx/连接被拒 (对方明确响应, 可计失效)
      timeout 超时/DNS失败/网络不可达 (测不准, 不计失效, 只标待核实, 避免
              腾讯云出口到国际站点的抖动把正常服务误下线)
    单次探测总时限 30 秒 (分块读 + 截止时间): 防止个别站点慢速滴答
    (dribble) 让 read() 永远等不满 200KB 而挂住整个核对.
    """
    import time as _time

    deadline = _time.monotonic() + 30
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            chunks, total = [], 0
            while total < 200_000 and _time.monotonic() < deadline:
                chunk = resp.read(min(8192, 200_000 - total))
                if not chunk:
                    break
                chunks.append(chunk)
                total += len(chunk)
            text = b"".join(chunks).decode("utf-8", "ignore")
            free = ("free" in text.lower()) or ("免费" in text)
            return "ok", resp.status, free
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 406, 418, 503):
            return "blocked", e.code, False
        if e.code in (404, 410) or e.code >= 500:
            return "fail", e.code, False
        return "blocked", e.code, False
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
        msg = str(e)
        if isinstance(e, ConnectionRefusedError) or "Connection refused" in msg:
            return "fail", msg[:100], False
        return "timeout", msg[:100], False


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def pii_scan():
    """扫 data/*.json、web/*、forum_seed.json; 返回 [(文件, 类型, 片段)]."""
    hits = []
    targets = list(DATA.glob("*.json"))
    web = ROOT / "web"
    if web.is_dir():
        targets += [p for p in web.iterdir() if p.is_file() and not KEY_FILE_RE.match(p.name)]
    for path in targets:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        # 本站公开 IP 是公开的站点地址, 不是个人信息, 先去掉再扫
        text_wo_ip = text.replace(SITE_IP, "")
        for label, pat in PII_PATTERNS:
            for m in pat.finditer(text_wo_ip):
                hits.append((str(path.relative_to(ROOT)), label, m.group(0)[:40]))
    return hits


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    state = {}
    if STATE_FILE.is_file():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    lines = [f"每日核对 {TODAY} (root={ROOT})"]
    changed, checked, ok_n, blocked_n, fail_n, no_link = [], 0, 0, 0, 0, 0

    for fname, key in [("servers.json", "servers"), ("models.json", "models"),
                       ("tools.json", "tools"), ("tutorials.json", "tutorials")]:
        path = DATA / fname
        if not path.is_file():
            lines.append(f"[{key}] 缺文件 {fname}, 跳过")
            continue
        entries = load_json(path)
        dirty = False
        # 并发核对 (10 路): 74 条顺序跑要十几分钟, 并发后 1-2 分钟
        jobs = [(i, (e.get("link") or e.get("url") or "")) for i, e in enumerate(entries)]
        results = {}
        with ThreadPoolExecutor(max_workers=10) as ex:
            for i, r in zip([j[0] for j in jobs],
                            ex.map(lambda j: fetch(j[1]) if j[1] else ("nolink", "", False), jobs)):
                results[i] = r
        for idx, e in enumerate(entries):
            name = e.get("name") or e.get("title") or "?"
            url = e.get("link") or e.get("url") or ""
            skey = f"{key}:{name}"
            if not url:
                no_link += 1
                lines.append(f"[{key}] {name}: 无链接, 不核对 (status={e.get('status')})")
                continue
            checked += 1
            kind, code, free = results[idx]
            if kind == "ok":
                ok_n += 1
                state.pop(skey, None)
                # 本脚本之前把该条标成待核实, 现在复查通过 -> 恢复原状态 (只恢复自己改过的)
                prev = state.pop(skey + "|prev", None)
                if prev and e.get("status") == STATUS_CHECK.get(key):
                    e["status"] = prev
                    e["updated"] = TODAY
                    dirty = True
                    changed.append(f"{key}/{name} -> {prev} (复查通过, 恢复)")
                lines.append(f"[{key}] {name}: OK {code} free提及={free} (status={e.get('status')})")
            elif kind == "blocked":
                blocked_n += 1
                state.pop(skey, None)
                lines.append(f"[{key}] {name}: BLOCKED {code} (机器人墙/限流, 不算失效, status={e.get('status')})")
            elif kind == "timeout":
                fail_n += 1
                # 超时测不准: 不计失效 (不进 state), 只标待核实等人看; 记下原状态以便复查通过后恢复
                check = STATUS_CHECK[key]
                if key != "tutorials" and e.get("status") not in (check, STATUS_DOWN[key]):
                    state[skey + "|prev"] = e.get("status")
                    e["status"] = check
                    e["updated"] = TODAY
                    dirty = True
                    changed.append(f"{key}/{name} -> {check} (测不准: 超时/DNS/网络不可达)")
                lines.append(f"[{key}] {name}: TIMEOUT {code} (测不准, 不计失效, status={e.get('status')})")
            else:
                fail_n += 1
                strikes = state.get(skey, 0) + 1
                state[skey] = strikes
                if key == "tutorials":
                    lines.append(f"[{key}] {name}: FAIL {code} 第{strikes}次, 只记录不改")
                elif strikes >= 2:
                    down = STATUS_DOWN[key]
                    if e.get("status") != down:
                        e["status"] = down
                        e["updated"] = TODAY
                        dirty = True
                        changed.append(f"{key}/{name} -> {down} (连续{strikes}次失败)")
                    lines.append(f"[{key}] {name}: FAIL {code} 第{strikes}次 -> 已下线 {STATUS_DOWN[key]}")
                else:
                    check = STATUS_CHECK[key]
                    if e.get("status") not in (check, STATUS_DOWN[key]):
                        state[skey + "|prev"] = e.get("status")
                        e["status"] = check
                        e["updated"] = TODAY
                        dirty = True
                        changed.append(f"{key}/{name} -> {check} (第1次失败)")
                    lines.append(f"[{key}] {name}: FAIL {code} 第1次 -> 标{check}")
        if dirty:
            save_json(path, entries)

    try:
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        lines.append(f"state 写失败: {e}")

    # 本站自检
    lines.append("--- 本站自检 ---")
    site_ok = True
    for p in ["/", "/sitemap.xml", "/robots.txt", "/api/health"]:
        kind, code, _ = fetch(f"http://127.0.0.1{p}")
        lines.append(f"本站 {p}: {kind} {code}")
        if kind != "ok":
            site_ok = False

    # 日志瘦身: 访问日志留 90 天, 登录日志留 365 天 (只删旧日志, 不动用户与帖子)
    lines.append("--- 日志瘦身 ---")
    try:
        import sqlite3
        db = ROOT / "data" / "forum.db"
        if db.is_file():
            conn = sqlite3.connect(str(db), timeout=5)
            try:
                now = int(__import__("time").time())
                a = conn.execute(
                    "DELETE FROM access_logs WHERE created_at < ?", (now - 90 * 86400,)
                ).rowcount
                b = conn.execute(
                    "DELETE FROM login_logs WHERE created_at < ?", (now - 365 * 86400,)
                ).rowcount
                conn.commit()
                lines.append(f"清理 access_logs {a} 条(>90天), login_logs {b} 条(>365天)")
            finally:
                conn.close()
        else:
            lines.append("forum.db 不存在, 跳过")
    except Exception as e:
        lines.append(f"日志清理失败: {e}")

    # 个人信息复查
    lines.append("--- 个人信息复查 ---")
    hits = pii_scan()
    if hits:
        for f, label, frag in hits:
            lines.append(f"PII命中 {f} [{label}] {frag}")
    else:
        lines.append("无命中 (邮箱/手机号/实例ID/用户名/内网IP 均未检出; 本站公开 IP 已白名单)")

    lines.append(f"--- 汇总: 核对 {checked} 条, OK {ok_n}, 墙 {blocked_n}, 失败 {fail_n}, 无链接 {no_link}; "
                 f"改动 {len(changed)} 条; 本站 {'正常' if site_ok else '异常'}; PII {'有命中!' if hits else '干净'} ---")
    for c in changed:
        lines.append(f"改动: {c}")

    log_path = LOG_DIR / f"daily_check_{TODAY}.log"
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    if hits:
        return 2
    if not site_ok:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
