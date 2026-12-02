# 免费资源中心 - HTTPS 准备说明

## 现状

站目前只有 HTTP (80 端口), 访问地址是裸 IP `http://129.204.38.174/`。
Let's Encrypt 等公开 CA **不能给裸 IP 发证书**, 所以没有域名之前上不了
浏览器信任的 HTTPS。这是客观限制, 不是配置问题。

已做好的准备 (本次已部署):

- `deploy/nginx.conf` 底部留了 HTTP -> HTTPS 跳转的注释模板, 有域名后取消注释即用。
- 静态资源与数据 JSON 已分缓存策略, 上 HTTPS 后不用再改。
- 安全响应头已加 (X-Content-Type-Options、X-Frame-Options、Referrer-Policy)。

## 有域名后三步启用

```bash
# 1. 域名解析: 在域名商处把 A 记录指到服务器 IP
# 2. 装 certbot 并领证 (Ubuntu 24.04, 在腾讯云上跑):
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d <你的域名>   # 按提示输邮箱, 选"把 HTTP 跳到 HTTPS"
# 3. 验证:
curl -s -o /dev/null -w "HTTP %{http_code}\n" https://<你的域名>/
curl -s -o /dev/null -w "HTTP %{http_code}\n" http://<你的域名>/   # 应 301 到 https
```

certbot 会自动配 443 server 与续期定时任务 (`systemctl list-timers | grep certbot`)。
领证后把 `web/sitemap.xml`、`web/robots.txt` 里的 `http://129.204.38.174/`
换成 `https://<你的域名>/`, 重新部署, 再向 Bing/百度重提收录。

## 不要做的事

- 不要用自签名证书顶上去: 浏览器会报不安全, 反而把用户吓跑。
- 证书私钥只放服务器 `/etc/letsencrypt/`, 绝不写进仓库或聊天。
