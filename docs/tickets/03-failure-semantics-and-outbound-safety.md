# 03: 失败语义、重定向拒绝与错误脱敏

**What to build:** 让每个失败路径 fail-closed 且不泄漏凭据：provider 非 0 errcode 与 HTTP 非 2xx 都是 `ConnectorError`；不跟随重定向；错误消息不含 token/secret；非回环明文 http 与非 https URL 被拒绝。

**Blocked by:** 01-signed-text-slice.md

**Status:** done

- [x] `errcode != 0`（如 310000）或非整数 errcode 抛 `ConnectorError`，消息包含错误码，不是成功结果。
- [x] HTTP 500 与 302 抛 `ConnectorError` 且消息不含 `access_token`/签名密钥；重定向时 fixture 只收到一次请求。
- [x] 缺少 `access_token` 的 webhook、非回环 `http://` URL 抛 `ConnectorUnavailableError`（不发请求）。
- [x] 对 `src/` 与 `acps-connector.json` 的协议关键词扫描无命中；全量测试在 3.12 本地通过。
