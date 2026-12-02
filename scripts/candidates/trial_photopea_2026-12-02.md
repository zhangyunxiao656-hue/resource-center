# 试用记录: Photopea (2026-12-02)

- 候选来源: 免费在线修图工具, 本次爬取流程筛出 (free-for.dev 清单有收录, 站上此前未列)。
- 试用方式: 直接打开官网实测, 无需注册登录 (无账号、无绑卡、无付费)。
- 核实结果 (通过, 已上站):
  - `GET https://www.photopea.com/` -> HTTP 200, 16444 字节, 0.92 秒, 无跳转到登录页。
  - 标题: `Photopea | Online Photo Editor`。
  - 免费表述 (页面原文): `Free Online Photo Editor`、`Do Online Photo Editing in your browser for free!`、
    `Unlock your creativity with the best free photo editor.`。
  - 登录墙: 无 (首页即编辑器入口, 不强制登录)。
  - 限制 (如实记): 免费版带广告, 付费可去广告; 属于"免费可用、付费可选", 不是"全免费无限制"。
- 上站: `data/tools.json` 新增 Photopea (媒体工具, 免费, 可用, 链接 https://www.photopea.com/),
  随本次部署包同步到腾讯云, 首页/工具板块 curl 验证通过后为准。
- 同批另测: Squoosh (HTTP 200, 但首屏 HTML 未出现 free 字样, 需人工再核, 本次不上站);
  StackBlitz (HTTP 200, 首屏 HTML 未出现 free 字样, 本次不上站)。
