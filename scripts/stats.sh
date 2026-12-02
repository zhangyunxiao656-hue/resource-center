#!/usr/bin/env bash
# 免费资源中心 - 访问量统计 (cron 每天 04:05, 见 install.sh)
# 读 /var/log/nginx/access.log (当前文件; logrotate 默认每周轮转, 跨周数据以周为界),
# 输出 monitor/stats-YYYY-MM-DD.txt 与 monitor/stats-latest.json:
# 总请求、独立 IP、状态码分布、TOP 10 路径、TOP 10 IP、5xx 数、疑似爬虫占比.
# 不新增接口、不写库, 纯日志统计.
set -u
APP_ROOT="${RP_ROOT:-/home/ubuntu/resource-platform}"
MON_DIR="$APP_ROOT/monitor"
LOG="/var/log/nginx/access.log"
TODAY="$(date +%Y-%m-%d)"
OUT="$MON_DIR/stats-$TODAY.txt"
JSON_OUT="$MON_DIR/stats-latest.json"
mkdir -p "$MON_DIR"
{
echo "访问统计 $TODAY (来源: $LOG)"
if [ ! -r "$LOG" ]; then echo "日志不可读: $LOG"; exit 1; fi
TOTAL=$(wc -l < "$LOG")
UNIQ=$(awk '{print $1}' "$LOG" | sort -u | wc -l)
echo "总请求(当前日志文件累计): $TOTAL"
echo "独立 IP: $UNIQ"
echo "--- 状态码 ---"
awk '{print $9}' "$LOG" | sort | uniq -c | sort -rn
echo "--- 5xx ---"
awk '$9 ~ /^5/ {c++} END {print c+0}' "$LOG"
echo "--- TOP 10 路径 ---"
awk '{print $7}' "$LOG" | sort | uniq -c | sort -rn | head -10
echo "--- TOP 10 IP ---"
awk '{print $1}' "$LOG" | sort | uniq -c | sort -rn | head -10
echo "--- AI 爬虫 (按 UA 识别, 只留痕不拦截) ---"
AI_RE='GPTBot|ClaudeBot|CCBot|anthropic-ai|PerplexityBot|Google-Extended|Applebot-Extended|Meta-ExternalAgent|Bytespider|cohere-ai|DuckAssistBot|omgilibot|OAI-SearchBot|DeepSeekBot'
grep -iE "$AI_RE" "$LOG" | wc -l
grep -ioE "$AI_RE" "$LOG" | sort | uniq -c | sort -rn | head -10
grep -iE "$AI_RE" "$LOG" | tail -5 > "$MON_DIR/crawler-$(date +%Y-%m-%d).txt" || true
echo "爬虫明细样本见: $MON_DIR/crawler-$(date +%Y-%m-%d).txt"
echo "--- 今日请求 (按日志日期) ---"
DAY="$(date +%d/%b/%Y)"
grep -c "\[$DAY" "$LOG" || true
} | tee "$OUT"
python3 - "$LOG" "$JSON_OUT" <<'PYEOF'
import json, re, sys
from collections import Counter
log, out = sys.argv[1], sys.argv[2]
total, ips, codes, paths = 0, Counter(), Counter(), Counter()
try:
    with open(log, encoding="utf-8", errors="ignore") as f:
        for line in f:
            total += 1
            m = re.match(r'(\S+) \S+ \S+ \[[^\]]+\] "\S+ (\S+) [^"]*" (\d{3})', line)
            if not m:
                continue
            ips[m.group(1)] += 1
            paths[m.group(2)] += 1
            codes[m.group(3)] += 1
except FileNotFoundError:
    pass
data = {"date": __import__("datetime").date.today().isoformat(), "total_requests": total,
        "unique_ips": len(ips), "status": dict(codes),
        "top_paths": paths.most_common(10), "top_ips": ips.most_common(10),
        "errors_5xx": sum(v for k, v in codes.items() if k.startswith("5"))}
with open(out, "w", encoding="utf-8") as f:
    json.dump(data, f, ensure_ascii=False, indent=2)
print("JSON:", out)
PYEOF
find "$MON_DIR" -name 'stats-*.txt' -mtime +30 -delete
