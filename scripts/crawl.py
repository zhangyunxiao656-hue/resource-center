#!/usr/bin/env python3
"""免费资源中心 - 自动爬取 + 筛选脚本.

定期 (每周日 05:00 cron) 从公开榜单/清单抓新资源, 只爬公开信息, 不碰用户账号:
  1. free-for.dev 的 GitHub README (raw): 按 "## 分类" 解析条目 (名字 + 链接 + 一行描述)
  2. https://free-for.dev/ 首页 HTML: 提取外链 (JS 渲染部分抓不到就以源 1 为主)
  3. https://lowendbox.com/tag/free/ : 免费 VPS 相关文章链接 (可失败, 不阻塞)
筛选 (免费、免卡优先):
  - 去重: 名字/域名已在 data/servers.json、models.json、tools.json 里的跳过
  - 排除已知要卡/已死/已列入"已停用"的域名 (DENY_DOMAINS)
  - 只要链接能打开 (200/3xx; 403/429 算墙, 留待人工核, 不直接丢)
  - 输出候选到 scripts/candidates/candidates_YYYY-MM-DD.json + 报告
上站流程 (不自动上站): 候选须经 trial_check() 实测 (页面可达 + 免费字样 + 无登录墙)
并经人工确认后, 才由人写进 data/*.json 再部署. 脚本本身不写 data/.

只用标准库. 用法: python3 crawl.py [--out DIR] [--trial URL] [--trial-name NAME]
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(os.environ.get("RP_ROOT", "/home/ubuntu/resource-platform"))
DATA = ROOT / "data"
OUT_DIR = Path(os.environ.get("RP_CANDIDATES", str(ROOT / "scripts" / "candidates")))
TODAY = date.today().isoformat()
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) ResourceCenter-Crawl/1.0"}

SOURCES = [
    ("free-for-dev-readme",
     "https://raw.githubusercontent.com/ripienaar/free-for-dev/master/README.md"),
    ("free-for-dev-web", "https://free-for.dev/"),
    ("lowendbox-free", "https://lowendbox.com/tag/free/"),
]

# 已知要卡 / 已死 / 已在站上标"已停用" 的域名, 爬回来也直接排除
DENY_DOMAINS = {
    "oracle.com", "cloud.google.com", "azure.microsoft.com", "aws.amazon.com",
    "fly.io", "neoheberg.fr", "heroku.com",
}


def fetch_text(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read(500_000).decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return 0, f"ERR {e}"[:120]


def parse_markdown(md):
    """解析 free-for-dev README: '## 分类' 下的 '- [名字](链接) - 描述'."""
    out, section = [], "未分类"
    for line in md.splitlines():
        m = re.match(r"##\s+(.+)", line)
        if m:
            section = m.group(1).strip()
            continue
        m = re.match(r"\s*[-*]\s+\[([^\]]+)\]\((https?://[^)]+)\)\s*-?\s*(.*)", line)
        if m:
            out.append({"name": m.group(1).strip(), "url": m.group(2).strip(),
                        "desc": m.group(3).strip()[:200], "category": section,
                        "source": "free-for-dev-readme"})
    return out


def parse_html_links(html, source):
    out = []
    for m in re.finditer(r'<a[^>]+href="(https?://[^"]+)"[^>]*>([^<]{2,60})</a>', html):
        url, name = m.group(1), re.sub(r"\s+", " ", m.group(2)).strip()
        if any(x in url for x in ("free-for.dev", "github.com", "twitter.com", "wikipedia.org")):
            continue
        out.append({"name": name, "url": url, "desc": "", "category": "网页抓取",
                    "source": source})
    return out


def existing_names_domains():
    names, domains = set(), set()
    for fname in ("servers.json", "models.json", "tools.json"):
        p = DATA / fname
        if not p.is_file():
            continue
        try:
            entries = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        for e in entries:
            if e.get("name"):
                names.add(e["name"].strip().lower())
            link = e.get("link") or e.get("url") or ""
            if link:
                domains.add(urlparse(link).netloc.lower().replace("www.", ""))
    return names, domains


# 只收与本站范围相关的分类 (免费云服务器/容器/算力/AI模型/开发与媒体工具):
# 邮箱、团队协作、项目管理、表单、统计分析等通用 SaaS 不在本站范围, 直接排除.
RELEVANT_SECTION_KEYWORDS = [
    "major cloud", "web hosting", "paas", "iaas", "baas", "docker",
    "ci and cd", "ide", "design", "generative ai", "apis, data",
    "storage and media", "managed data", "dns", "cdn", "monitoring",
    "testing", "security and pki", "code quality", "tunneling",
    "remote desktop", "screenshot", "font", "cms", "source code repos",
    "code generation", "low-code", "log management", "domain",
    "cloud management", "other free resources", "crash and exception",
    "artifact repos", "code search", "package build",
    "网页抓取",  # LowEndBox 免费 offer 文章
]


def _in_scope(c):
    sec = (c.get("category") or "").lower()
    return any(k in sec for k in RELEVANT_SECTION_KEYWORDS)


def domain_of(url):
    try:
        return urlparse(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def trial_check(url, timeout=20):
    """试用核实 (无账号可做的部分): 页面可达 + 含免费字样 + 不跳登录墙.
    返回 dict: ok / status / free_mention / login_wall / evidence."""
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final = resp.geturl()
            body = resp.read(300_000).decode("utf-8", "ignore")
            low = body.lower()
            login_wall = any(x in final.lower() for x in ("/login", "/signin", "/sign-in", "login?"))
            return {"ok": True, "status": resp.status, "final_url": final,
                    "free_mention": ("free" in low) or ("免费" in body),
                    "login_wall": login_wall,
                    "title": (re.search(r"<title[^>]*>([^<]{1,120})</title>", body, re.I).group(1).strip()
                              if re.search(r"<title[^>]*>([^<]{1,120})</title>", body, re.I) else "")}
    except urllib.error.HTTPError as e:
        return {"ok": False, "status": e.code, "final_url": url,
                "free_mention": False, "login_wall": e.code in (401, 403),
                "title": f"HTTPError {e.code}"}
    except Exception as e:
        return {"ok": False, "status": 0, "final_url": url,
                "free_mention": False, "login_wall": False, "title": f"ERR {e}"[:120]}


def main(argv):
    out_dir = OUT_DIR
    trial_url, trial_name = None, None
    i = 0
    while i < len(argv):
        if argv[i] == "--out" and i + 1 < len(argv):
            out_dir = Path(argv[i + 1]); i += 2
        elif argv[i] == "--trial" and i + 1 < len(argv):
            trial_url = argv[i + 1]; i += 2
        elif argv[i] == "--trial-name" and i + 1 < len(argv):
            trial_name = argv[i + 1]; i += 2
        else:
            i += 1

    if trial_url:
        r = trial_check(trial_url)
        print(json.dumps({"trial": trial_name or trial_url, **r}, ensure_ascii=False, indent=2))
        return 0 if (r["ok"] and r["free_mention"] and not r["login_wall"]) else 1

    out_dir.mkdir(parents=True, exist_ok=True)
    raw, stats = [], {"sources": {}}
    for label, url in SOURCES:
        code, text = fetch_text(url)
        stats["sources"][label] = {"url": url, "status": code, "bytes": len(text)}
        if code != 200 or not text:
            continue
        if label == "free-for-dev-readme":
            raw += parse_markdown(text)
        else:
            raw += parse_html_links(text, label)
    stats["raw_count"] = len(raw)
    in_scope = [c for c in raw if _in_scope(c)]
    stats["in_scope_count"] = len(in_scope)

    names, domains = existing_names_domains()
    seen, cands = set(), []
    for c in in_scope:
        dom = domain_of(c["url"])
        key = (c["name"].lower(), dom)
        if not dom or key in seen:
            continue
        seen.add(key)
        if c["name"].lower() in names or dom in domains:
            continue
        if any(dom == d or dom.endswith("." + d) for d in DENY_DOMAINS):
            continue
        cands.append(c)
    stats["candidate_count"] = len(cands)

    # 逐个验可达性 (并发 10 路, 只验候选; 403/429 记 blocked, 不丢弃)
    from concurrent.futures import ThreadPoolExecutor

    def _check(c):
        code, text = fetch_text(c["url"], timeout=10)
        c["check_status"] = code
        c["check_free_mention"] = ("free" in text.lower()) or ("免费" in text)
        c["verdict"] = ("可试" if code == 200 else
                        "待人工核(墙)" if code in (403, 429, 406, 503) else "打不开")
        return c

    with ThreadPoolExecutor(max_workers=10) as ex:
        cands = list(ex.map(_check, cands))

    out_path = out_dir / f"candidates_{TODAY}.json"
    out_path.write_text(json.dumps({"date": TODAY, "stats": stats, "candidates": cands},
                                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"源: {stats['sources']}")
    print(f"抓到 {stats['raw_count']} 条原始, 范围内 {stats['in_scope_count']} 条,"
          f" 筛后候选 {len(cands)} 条 -> {out_path}")
    for c in cands[:40]:
        print(f"  [{c['verdict']}] {c['name']} | {c['url']} | {c.get('category','')} | http={c['check_status']} free={c['check_free_mention']}")
    if len(cands) > 40:
        print(f"  ... 另 {len(cands) - 40} 条见文件")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
