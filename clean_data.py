"""Clean the resource platform's public data.
Rule (user): only name + usage requirements on the public site.
Remove ALL personal info and usage info: emails, usernames, account IDs,
machine/instance names and IDs, dashboard/console links, IPs, credits/balances,
phone, registration progress, "my machine is running" narrative.
Keep: name, category, public free-tier specs, card (免卡/要卡), generic status,
and a short generic requirement note. Drop personal links (replace with the
service's public homepage where safe, else drop).
"""
import json
import os

BASE = os.path.expanduser("~/workspace/resource-platform/data")

# ---------- servers.json ----------
with open(os.path.join(BASE, "servers.json")) as f:
    servers = json.load(f)

# Clean overrides: name -> (specs, notes, link or None)
CLEAN = {
    "Oracle Always Free": (
        "Always Free 套餐，Ampere Arm 实例等；需绑卡，虚拟卡/预付卡官方明确不接受",
        "免费，需绑卡；另有免卡申请通道（审核制）",
        "https://www.oracle.com/cloud/free/",
    ),
    "GCP e2-micro": (
        "Google Cloud 免费套餐 e2-micro 实例",
        "免费，需绑卡",
        "https://cloud.google.com/free",
    ),
    "InstaBox": (
        "4 vCPU / 8 GiB / 20 GiB，Debian 系，30 分钟空闲自动暂停，单次最长运行随使用增长到 8 小时",
        "免费，需邮箱注册",
        "https://instabox.sh",
    ),
    "腾讯云轻量应用服务器": (
        "2核 / 2G / 3M / 40G，广州，Ubuntu 24.04",
        "免费，需实名；适合轻量应用与定时任务",
        "https://cloud.tencent.com/product/lighthouse",
    ),
    "HelioHost Johnny": (
        "免费档，存储 1000MB，免费域名，Plesk 面板",
        "免费，需邮箱注册；名额每天限量发放，先到先得",
        "https://www.heliohost.org",
    ),
    "ModelScope CPU": (
        "CPU 8核 / 32GB 长期免费，100G 持久化存储",
        "免费，CPU 长期可用；GPU 实例需另行申请",
        "https://modelscope.cn",
    ),
    "Altare": (
        "免费额度 4 GiB / 125% CPU / 40 GiB / 2 台",
        "免费，容量紧张时需排队等资源释放",
        "https://altare.gg",
    ),
    "Simular": (
        "4 vCPU / 8GB / 20GB 云电脑",
        "免费额度一次性，用完需充值；闲置自动休眠省额度",
        "https://simular.ai",
    ),
    "Serv00": (
        "3GB SSD / 512MB / 流量不限，无 root，禁代理",
        "免费，需人工审核（几小时到 72 小时）",
        "https://www.serv00.com",
    ),
    "Railway": (
        "免费 Limited Trial，每月 1 美元用量，1 项目 3 服务（1核/0.5G），闲置 5-10 分钟休眠；另有 ssh railway.new 免账号免卡 2核2G 临时机",
        "免费，需邮箱注册，免卡",
        "https://railway.com",
    ),
    "Render": (
        "免费 Hobby 档，免费 Web 服务（512M）+ 免费 Postgres（256M）+ 静态站，每月 750 实例小时，闲置 15 分钟休眠，无 SSH、无持久盘",
        "免费，GitHub 登录，免卡",
        "https://render.com",
    ),
    "Koyeb": (
        "免费实例 0.1核 / 512M / 2G，每组织 1 个，仅法兰克福/华盛顿，1 小时无流量缩到零",
        "免费，免卡；正在并入 Mistral，部署入口可能变化",
        "https://www.koyeb.com",
    ),
    "Wasmer": (
        "免费 Hobby 档：100 应用、500 部署/月、100 万请求/月、150GB 带宽；无 SSH、无定时任务、无备份",
        "免费，GitHub 登录，免卡；只能托管 Wasm 应用",
        "https://wasmer.io",
    ),
    "Back4App": (
        "免费档每次部署只跑 60 分钟",
        "免费，注册要求待核实",
        "https://www.back4app.com",
    ),
    "alwaysdata": (
        "终身免费 0 欧元，1G SSD / 256M 内存 / 0.25 核，3 天备份",
        "免费，注册要求待核实",
        "https://www.alwaysdata.com",
    ),
    "HidenCloud": (
        "2核 Arm64 / 3GB DDR5 / 15GB，每周手动续期，0 欧元/周",
        "免费，名额有限，需关注放号通知",
        "https://hidenfree.com/",
    ),
    "switched.cloud": (
        "4核 / 12G / 50G，root SSH，Docker 能用，Debian 13（容器可选 Alpine），10 个端口；新号送 3 天运行时间，之后靠 Cloud Token 续（1 点=1 天，做问卷/看广告攒）",
        "免费，注册表单只有用户名+密码；无备份、无快照，禁挖矿/spam",
        "https://switched.cloud",
    ),
    "Hoody": (
        "Free 档 2 vCPU / 3GB / 20GB，上限 3 台",
        "免费，需等候名额，有货发邮件通知",
        "https://hoody.com",
    ),
    "Cloady": (
        "免费档 0.5 vCPU / 1GB / 5GB，每月 10GB 出站，无到期日，每账号限 1 个免费工作区",
        "免费，需邮箱注册",
        None,
    ),
    "Uppcoder": (
        "Spark 免费档：1 Stack / 2GB 内存 / 1 数据库 / 2GB 磁盘 / 1 核 CPU / 每天 500 CPU 秒，永久免费常开",
        "免费，注册生效；适合放小应用或 API，禁代理",
        "https://uppcoder.com",
    ),
    "envs.net": (
        "免费 shell 账号，人工审批",
        "免费，需人工批复",
        "https://envs.net",
    ),
    "The Vibe Hosting": (
        "256MB，每月免费 0.90 美元额度",
        "免费，需注册",
        None,
    ),
    "Hax.co.id": (
        "1核 / 512MB、纯 IPv6、永久免费、每周手动续期",
        "免费，注册走 Telegram",
        "https://hax.co.id",
    ),
    "Neoheberg": (
        "免费 VPS",
        "免费，注册和使用须遵守平台条款",
        "https://neoheberg.fr",
    ),
    "Fly.io": (
        "最小常驻机 2.19 美元/月",
        "免费档需绑卡，无卡只有 1 美元额度，实际用不了",
        "https://fly.io",
    ),
    "Northflank": (
        "沙箱免费且常驻不休眠，20 美元/月额度，2 服务 2 任务 1 库",
        "需有效付款方式防滥用，要卡",
        "https://www.northflank.com",
    ),
    "EUserv VS2-free": (
        "月费 0，但一次性安装费 2.38 EUR",
        "免费，需核实安装费是否仍收",
        "https://www.euserv.com",
    ),
    "RackNerd 黑五主抽奖": (
        "主抽奖免费 VPS 等奖品，LowEndTalk 帖 223558",
        "免费参与，截止 2026-12-11 11:00 太平洋时间（北京时间 12-12 03:00）",
        None,
    ),
    "Kaggle": (
        "CPU 4核 / 30GB，每节 12 小时；GPU T4 需验证后才开",
        "免费，GPU 需身份验证",
        "https://www.kaggle.com",
    ),
    "飞桨 AI Studio": (
        "免费探索版，GPU 每周 48 小时，V100 32GB",
        "免费，需注册",
        "https://aistudio.baidu.com",
    ),
    "Lightning AI": (
        "免费 CPU Studio 4核 / 16GB；GPU 奖励小时要真实手机号",
        "免费，谷歌登录；GPU 需手机号",
        "https://lightning.ai",
    ),
    "HNHost": (
        "免费档 0 美元/无限期，2048MB 内存、5120MB 存储、5 个免费备份、3TB 带宽，Pterodactyl 面板",
        "免费，需 Discord 登录注册",
        None,
    ),
    "MCServerHost": (
        "免费 MC 服务器托管",
        "免费，注册需过验证",
        "https://mcserverhost.com",
    ),
    "hashbang.sh": (
        "512MB / 50% CPU / 150 进程上限，注册走 PGP 签名安装脚本",
        "免费 shell，非 VPS 节点",
        "https://hashbang.sh",
    ),
}

# Drop the duplicate personal account entry (same service as InstaBox).
DROP = {"InstaBox（小白号）"}

clean_servers = []
for s in servers:
    name = s.get("name", "")
    if name in DROP:
        continue
    if name not in CLEAN:
        print("WARN: no clean override for", name)
        # Safe default: keep name/category/card/status, drop link/notes/specs.
        clean_servers.append({
            "name": name,
            "category": s.get("category", ""),
            "free": s.get("free", True),
            "card": s.get("card", "待核实"),
            "status": s.get("status", "待核实"),
            "specs": "",
            "notes": "免费，注册要求待核实",
        })
        continue
    specs, notes, link = CLEAN[name]
    entry = {
        "name": name,
        "category": s.get("category", ""),
        "free": s.get("free", True),
        "card": s.get("card", "待核实"),
        "status": s.get("status", "待核实"),
        "specs": specs,
        "notes": notes,
    }
    if link:
        entry["link"] = link
    clean_servers.append(entry)

with open(os.path.join(BASE, "servers.json"), "w") as f:
    json.dump(clean_servers, f, ensure_ascii=False)
print("servers:", len(clean_servers), "entries")

# ---------- models.json ----------
with open(os.path.join(BASE, "models.json")) as f:
    models = json.load(f)
for m in models:
    # Point OpenRouter links at the public homepage, not the keys settings page.
    if m.get("link") == "https://openrouter.ai/settings/keys":
        m["link"] = "https://openrouter.ai"
    if m.get("name") == "GLM-4.7-Flash":
        m["notes"] = "永久免费，智谱 BigModel 免费层"
with open(os.path.join(BASE, "models.json"), "w") as f:
    json.dump(models, f, ensure_ascii=False)
print("models:", len(models), "entries")

# ---------- tools.json ----------
with open(os.path.join(BASE, "tools.json")) as f:
    tools = json.load(f)
TOOL_DESC = {
    "智谱 BigModel GLM": "智谱 BigModel 开放平台，GLM-4.7-Flash 永久免费",
    "Pollinations": "免 key 的免费 AI 接口，100 条/天/IP",
    "Scrapling": "网页抓取框架，支持隐形浏览器抓取与 Cloudflare 绕过",
    "rembg": "开源抠图工具",
    "Real-ESRGAN": "图片超分工具",
    "Ghost": "开源博客系统，可自托管",
    "Karing": "代理客户端，开源免费",
    "OmniVoice": "声音克隆与配音工具",
}
for t in tools:
    if t.get("name") in TOOL_DESC:
        t["desc"] = TOOL_DESC[t["name"]]
with open(os.path.join(BASE, "tools.json"), "w") as f:
    json.dump(tools, f, ensure_ascii=False)
print("tools:", len(tools), "entries")

# ---------- tutorials.json ----------
with open(os.path.join(BASE, "tutorials.json")) as f:
    tutorials = json.load(f)
TUT = {
    "免费AI做周报：3分钟搞定": {
        "desc": "用免费 AI 做周报，3 分钟搞定",
        "bv": "BV12v1DznENj",
        "url": "https://www.bilibili.com/video/BV12v1DznENj/",
    },
    "AI 做 PPT": {
        "desc": "用免费 AI 做 PPT",
        "bv": "BV1nV1ezhEyV",
        "url": "https://www.bilibili.com/video/BV1nV1ezhEyV/",
    },
    "AI 写论文：初稿不用憋三天，数字一个不错": {
        "desc": "同一批真实数据换个写法讲 AI 写论文，工具免登录免绑卡，约 12 秒出初稿",
        "bv": "BV1Nd1BzEEPS",
        "url": "https://www.bilibili.com/video/BV1Nd1BzEEPS/",
    },
    "数字启蒙系列：3-5 岁认数": {
        "desc": "小红书数字启蒙系列，3-5 岁认数",
    },
}
clean_tuts = []
for t in tutorials:
    title = t.get("title", "")
    if title not in TUT:
        print("WARN: no clean override for tutorial", title)
        continue
    nt = {"title": title, "platform": t.get("platform", ""), "desc": TUT[title]["desc"]}
    if "bv" in TUT[title]:
        nt["bv"] = TUT[title]["bv"]
        nt["url"] = TUT[title]["url"]
    clean_tuts.append(nt)
with open(os.path.join(BASE, "tutorials.json"), "w") as f:
    json.dump(clean_tuts, f, ensure_ascii=False)
print("tutorials:", len(clean_tuts), "entries")

# ---------- forum_seed.json (generic rewrites, no personal usage) ----------
forum_seed = [
    {
        "author": "站长",
        "category": "新人必看",
        "title": "新人必看：免费云服务器怎么选（免卡路线汇总）",
        "content": "想找免费云服务器，先分清三条线：免卡真免费、要卡免费、抽奖碰运气。长期 0 元常驻一般只有 Oracle 和 GCP，但两家都要绑卡；免卡能直接用的有 InstaBox、腾讯云轻量、Railway、Render、Wasmer 这些。别信帖子说的每一家，Fly.io 和 Northflank 官网都写明要卡，Uberspace 首月免费之后要付费。注册前先看清免费档的真实配置和限制，兑换或领之前核对实际商品，别拿购买页的配置当免费档的配置。",
        "replies": [
            {"author": "小黑", "content": "补充一条：Serv00 和 envs.net 这类免费 shell 要等人工审核，别急，审核窗口内没回音也别重复提交。HelioHost Johnny 名额每天限量放，手动点基本抢不过脚本，要用脚本轮询。"},
            {"author": "站长", "content": "另外提醒：任何要你绑卡、付费、输验证码的免费服务，先停下来问一声。免费优先、不绑卡是底线。"},
        ],
    },
    {
        "author": "小黑",
        "category": "免费AI",
        "title": "免费 AI 模型实测交流：你用过哪个免费模型",
        "content": "免费模型名单每天会变，用前先扫一遍。OpenRouter 免费档要 key，每天有限额；OpenCode Zen 的免费模型只能在 OpenCode 里用。免费模型够写脚本、改文档，但别指望它稳定，上游限流是常事。注意名单里有些仅监控的模型（比如音频输出、非聊天类型），别当聊天模型调，会报错。",
        "replies": [
            {"author": "站长", "content": "实测感受：免费模型够写脚本、改文档，但别指望它稳定，上游限流是常事。重要任务还是留给已验证的永久免费模型。"},
            {"author": "小黑", "content": "对，调之前先看清模型类型：音频输出、非聊天模型都不能当聊天模型用。"},
        ],
    },
    {
        "author": "站长",
        "category": "资源分享",
        "title": "资源分享：你发现的好用免费工具",
        "content": "分享几个实测能用的免费工具：FreeToken-Bots 路由免费模型，Pollinations 免 key 每天 100 条，Scrapling 和 Crawl4AI 抓网页，yt-dlp 下音视频，rembg 抠图、Real-ESRGAN 超分。想蹲福利的可以试试开源的 Freebie Radar，63 个数据源，AI 过滤真假福利，能 Docker 部署到自己 VPS 上。",
        "replies": [
            {"author": "小黑", "content": "Freebie Radar 仓库在 GitHub 上搜 ZiChuanLan/freebie-radar，有在线体验站。"},
            {"author": "站长", "content": "提醒一句：工具免费不等于无限量，Pollinations 共享出口额度就可能耗尽，换个出口就好了。"},
        ],
    },
    {
        "author": "小黑",
        "category": "求助问答",
        "title": "求助：HelioHost 抢名额有什么技巧",
        "content": "HelioHost Johnny 名额每天 08:00 放，窗口只有一两秒，没抢到很正常。经验：提前几分钟起每 100ms 轮询 monitor.php?plan=9，放到 0 就抢 reserve；抢到后填邮箱和用户名，停在密码那步。浏览器作备份，但手动点基本抢不过脚本。脚本要提前跑通测试轮，别等到放号那一刻才调试。",
        "replies": [
            {"author": "站长", "content": "关键点：脚本要提前跑通测试轮，确认机制没问题才敢上。"},
            {"author": "小黑", "content": "另外 Tommy 档要 2 美元捐赠、Morty 是付费档，抢的时候别点错，Johnny 才是免费档。"},
        ],
    },
]
with open(os.path.join(BASE, "forum_seed.json"), "w") as f:
    json.dump(forum_seed, f, ensure_ascii=False)
print("forum_seed:", len(forum_seed), "posts")

print("DONE")
