# Research — deerflow.dingtalk

## 问题

钉钉自定义群机器人的官方 webhook 请求格式与加签算法是什么？原 DeerFlow `send_message` 的字段、默认值与边界是什么？

## 一手来源

- 钉钉官方文档：自定义机器人接入 — https://open.dingtalk.com/document/orgapp/custom-robot-access
- DeerFlow 参考实现（本工作区）：`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/business.py` 中 `send_message` 与 `_request`。
- DeerFlow 能力目录（本工作区）：`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/builtin.json` 中 `dingtalk` 条目（原目录插件声明，仅作语义来源）。

## 调研结论（固定在 0.1.0 的行为）

- 机器人 webhook 是 `POST https://oapi.dingtalk.com/robot/send?access_token=...`；加签时再带 `timestamp`（毫秒）与 `sign`。
- `sign = Base64(HMAC-SHA256(secret, f"{timestamp}\n{secret}"))`，在 URL 中需百分号编码。
- `text` 消息体为 `{"msgtype":"text","text":{"content":...}}`；`markdown` 消息体为 `{"msgtype":"markdown","markdown":{"title":...,"text":...}}`。
- 成功响应 `errcode == 0`；非 0 是业务拒绝（如签名不匹配 310000），应视为失败。
- 原实现限制：正文非空且不超过 2048 UTF-8 字节（text 与 markdown 相同）；`title` 非空且 ≤100 字符，默认 `Notification`，text 只校验不发送；`message_type` 仅 `text`/`markdown`。
- 原实现使用独立 `access_token`/`sign_secret` 凭据；本项目按用户指定的环境变量约定使用完整 `DINGTALK_WEBHOOK_URL` + `DINGTALK_SECRET`，签名的输入与输出不变。

## 方法说明

本仓库由独立 connector 项目承接 DeerFlow 原 `builtin.json` 的 `dingtalk` 能力（用户 R-05：每个 connector 新立项）。
API 事实取自 provider 官方文档与原 DeerFlow 参考实现（`deerflow-enterprise/source/deer-flow/backend/packages/harness/deerflow/capabilities/` 下的 `business.py` 与 `builtin.json`）；
测试全部离线（HTTP 类 connector 用本地 loopback fixture，database connector 用临时 SQLite 文件），不依赖真实凭据或外网。此文件只记录调研结论，不包含任何协议实现。
