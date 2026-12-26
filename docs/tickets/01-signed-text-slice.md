# 01: 加签文本群消息纵切：manifest → 钉钉 webhook → 共享 runtime 装载

**What to build:** 第一发 tracer bullet：manifest 声明 `deerflow.dingtalk.send_message`；`CONNECTOR.invoke` 通过官方自定义群机器人 webhook 发送 text 消息并按官方规则加签；缺凭据时抛 `CAPABILITY_UNAVAILABLE`；manifest 可被共享 runtime loader 装载。

**Blocked by:** None (can start immediately)

**Status:** done

- [x] `load_manifests` 成功装载 manifest，`connector_id == deerflow.dingtalk`、`capability_count == 1`、origin 为 `deerflow.dingtalk`，且 `capabilities()` 与 manifest 完全一致。
- [x] invoke 向 `DINGTALK_WEBHOOK_URL` 发 POST，保留 `access_token` 并追加毫秒 `timestamp` 与独立计算可验证的 HMAC-SHA256/Base64 `sign`。
- [x] text 请求 JSON 为 `{"msgtype":"text","text":{"content":...}}`，errcode=0 时返回 `{"sent": true}`。
- [x] 缺 `DINGTALK_WEBHOOK_URL` 或 `DINGTALK_SECRET` 时抛 `ConnectorUnavailableError`（`code=CAPABILITY_UNAVAILABLE`，消息带前缀），且 fixture 未收到请求。
- [x] 本地 `http.server` fixture 离线测试通过。
