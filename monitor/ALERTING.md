# 免费资源中心 - 监控告警说明

## 监控是怎么跑的

- `scripts/monitor.sh` 由腾讯云 crontab 每 5 分钟跑一次。
- 每次查三路: 本机首页 `http://127.0.0.1/`、本机后端 `http://127.0.0.1:8000/api/health`、
  公网首页 `http://129.204.38.174/`。
- 结果写 `monitor/last_check.json` (每次都写, 含三路状态码与时间)。
- 出问题才写 `monitor/alerts.log`, 并立即自愈一次:
  - 后端不通 -> `systemctl restart resource-platform-api`, 5 秒后复查, 记 RECOVERED 或 STILL-DOWN。
  - 首页不通 -> `nginx reload` (不行则 restart), 复查后同样记结果。

## 告警怎么报到主聊

监控脚本在腾讯云上, 自己不会发消息。告警的上报链路是:

1. `monitor/alerts.log` 每天随异地备份被拉到 InstaBox (`scripts/pull_backup.sh`,
   含 `last_check.json` 一起拉)。
2. 每日早简报 / 08:30 全空间核对时, 小黑读 InstaBox 上的 `alerts.log`,
   有新增 ALERT/STILL-DOWN 就在主聊汇报, 附时间与自愈结果。
3. 紧急情况下任何人可直接看腾讯云本机日志:
   `tail -50 /home/ubuntu/resource-platform/monitor/alerts.log`。

## 告警日志格式

```
[2026-12-02 10:30:01 CST] ALERT api-down api_health=000 home_local=200 home_pub=200 -> restart resource-platform-api
[2026-12-02 10:30:07 CST] RECOVERED api 恢复 (restart 后 health=200)
```

只记失败与恢复, 正常时不写, 日志 30 天瘦身一次 (monitor.sh 自带)。
