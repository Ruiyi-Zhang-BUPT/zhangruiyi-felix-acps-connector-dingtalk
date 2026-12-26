# Spec — deerflow.dingtalk (acps_connector_dingtalk)

> 来源：DeerFlow 原 `builtin.json` / 原 in-tree 业务能力语义，以及 `docs/research.md` 记录的一手来源。
> 发布方式：本地仓库（独立项目，`main` 分支），未 push；票据在 `docs/tickets/`。

## Problem Statement

DeerFlow 原先只通过 in-tree 的业务 stdio adapter 暴露钉钉群通知，这项能力不在 ACPs 原生能力目录中，也不受共享 runtime 的 consent/audit/policy 治理。用户要求原目录插件能力全部 ACPs 原生重写、拆为独立 connector 项目（R-04/R-05），且不能以删除/停用代替。

## Solution

提供独立 repo `zhangruiyi-felix-acps-connector-dingtalk`：manifest 声明 `deerflow.dingtalk.send_message`，entrypoint 的 `CONNECTOR` 用官方自定义群机器人 webhook（加签）发送 text/markdown；凭据只从环境变量读取，缺凭据抛 `CAPABILITY_UNAVAILABLE`；共享 runtime 经 `ACPS_CONNECTOR_SPECS` 装载并治理。

## User Stories

1. 作为群通知发送者，我想把一段文本发到已配置的钉钉群机器人，以便团队及时收到通知。
2. 作为群通知发送者，我想发送带标题的 Markdown 消息，以便公告排版清晰。
3. 作为调用方，我想在省略 `message_type` 时默认发送 `text`，以便简单调用不必关心类型。
4. 作为调用方，我想在省略 `title` 时使用 `Notification`，以便兼容原 `send_message` 的默认值。
5. 作为调用方，我想传 `markdown` 时把 `title` 放进 markdown 结构，以便钉钉展示标题。
6. 作为群机器人管理员，我想让连接器按官方算法对每次请求签名（毫秒时间戳 + HMAC-SHA256 + Base64），以便只接受持有密钥的请求。
7. 作为群机器人管理员，我想让签名参数与已有 `access_token` 合并到查询串，以便直接复用现有 webhook URL。
8. 作为调用方，我想用 UTF-8 字节数限制正文（2048），以便与钉钉官方限制一致。
9. 作为调用方，我想在正文为空、类型非法、标题为空或过长、出现未知字段时收到 `ConnectorInputError`，以便错误在发请求前暴露。
10. 作为 runtime 使用者，我想在未配置 `DINGTALK_WEBHOOK_URL` 或 `DINGTALK_SECRET` 时收到 `CAPABILITY_UNAVAILABLE`（fail-closed），以便不出现假成功。
11. 作为 runtime 使用者，我想在钉钉返回非 0 `errcode` 或 HTTP 非 2xx 时得到 `ConnectorError`，以便记错误审计而不是成功。
12. 作为安全审查者，我想让错误消息不含 `access_token` 或签名密钥，以便日志不泄漏凭据。
13. 作为安全审查者，我想让连接器不跟随 HTTP 重定向，以免带 token 的 URL 被重放到其它主机。
14. 作为 runtime 装载方，我想让 manifest 通过 `ACPS_CONNECTOR_SPECS` + `load_manifests` 校验，并与 `capabilities()` 完全一致，以便 `/acps/v1/capabilities` 出现 `deerflow.dingtalk.send_message` 且 `origin` 为 `deerflow.dingtalk`。
15. 作为集成者，我想在仓库内看到红→绿测试证据与本地 fixture 测试，以便不依赖真实凭据也能复核行为。

## Implementation Decisions

- 能力 id 固定为 `deerflow.dingtalk.send_message`（connector_id = `deerflow.dingtalk`，前缀符合 G1 合同）；一个能力承载原 `send_message` 的 text/markdown 两种形态。
- 凭据来自环境变量 `DINGTALK_WEBHOOK_URL`（完整 URL，含 `access_token`）与 `DINGTALK_SECRET`；payload 中不出现凭据字段。
- 实现只用 Python 标准库 `urllib`/`hmac`/`hashlib`/`base64`；入口为同进程 import 的 `CONNECTOR` 对象（`capabilities()` + `invoke(capability_id, payload)`），不启动网络服务。
- 保留原 `send_message` 语义：`content`、`message_type`（默认 text、枚举 text/markdown）、`title`（默认 Notification、1–100 字符）；text 与 markdown 的 UTF-8 字节上限均为 2048。
- 加签：毫秒时间戳 + HMAC-SHA256(secret, timestamp + 换行 + secret) + Base64，追加到查询串；每次调用使用当前时间。
- 只接受 https webhook；为离线测试允许 http 仅限回环主机（127.0.0.1/localhost/::1）。
- 出站请求 20 秒超时、响应上限 2 MB、不跟随重定向；响应必须是 `errcode` 为整数 0 的 JSON 对象，成功返回 `{"sent": true}`。
- 错误分层：输入/契约 `ConnectorInputError`，provider/网络失败 `ConnectorError`，缺凭据 `ConnectorUnavailableError`（`code = CAPABILITY_UNAVAILABLE`，消息前缀 `CAPABILITY_UNAVAILABLE:`）。
- 声明 `allowed_purposes = [notify.group, alert.delivery]`、`max_data_class = internal`、`allow_raw_sensitive = false`、`retention_days = 30`。
- `capabilities()` 返回深拷贝，防止调用方修改内部声明；manifest 与模块内声明由测试断言一致。

## Testing Decisions

- 公共 seam：`CONNECTOR.capabilities()`、`CONNECTOR.invoke(capability_id, payload)`，以及 manifest + 共享 runtime `load_manifests`。测试只断言外部可观察行为：发出的 HTTP 请求、返回结果、异常类型与消息。
- 本地 seam：`http.server.ThreadingHTTPServer` fixture 记录真实请求；测试解析查询串、独立计算 HMAC 期望值、断言 JSON body、header，不 mock 内部函数。
- 覆盖：text/markdown 请求形状、加签算法、UTF-8 字节边界、标题/类型/未知字段校验、provider errcode、HTTP 500、重定向拒绝、缺凭据 `CAPABILITY_UNAVAILABLE`、token 不泄漏、`capabilities()` 防篡改、manifest↔`capabilities()` 一致、共享 loader 装载。
- 预期值来自官方文档/原实现（独立来源），不由被测代码计算。
- TDD 证据：`docs/evidence/red.txt`（实现前测试 collection 失败 `ModuleNotFoundError`）→ `docs/evidence/green.txt`（25 passed）。
- CI：GitHub Actions 在 Python 3.12 与 3.13 上安装 pytest 并跑全部测试；runtime 契约测试在未提供 `acps_refactored` 时 `importorskip`。

## Out of Scope

- 不读取聊天、文档或日历；不提供钉钉其它 API。
- 不接收/回复群消息，不管理机器人配置或 token 刷新。
- 不实现 consent/audit/policy（由共享 runtime 负责），不自行返回 allow/deny。
- 不提供重试/补偿/去重；调用方在投递结果不确定时自行检查。
- 不包含任何非 ACPs 的协议服务端、SDK 或端点。

## Further Notes

- 真实钉钉凭据未提供：本地 fixture 只能验证请求形状与签名，真实外部调用属 G4 未验证缺口。
- `provider_aic` 为默认 salt `0x1234` 下可校验的示例 AIC；如 runtime 使用其它 salt，需重新签发。
- `retention_days=30` 为能力声明值；connector 本身不持久化任何消息内容。
