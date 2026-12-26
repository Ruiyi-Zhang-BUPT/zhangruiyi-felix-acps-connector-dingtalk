# 02: Markdown 标题与消息边界

**What to build:** 在发送纵切上补齐 markdown 形态与输入边界：`title` 进入 markdown 结构、text 只校验标题不发送；UTF-8 字节上限 2048；`title` 1–100 字符；未知字段与非法值在发请求前被拒绝。

**Blocked by:** 01-signed-text-slice.md

**Status:** done

- [x] markdown 请求 JSON 为 `{"msgtype":"markdown","markdown":{"title":<title>,"text":<content>}}`，`message_type` 默认 text。
- [x] `title` 省略时为 `Notification`；空、纯空白或超过 100 字符抛 `ConnectorInputError`。
- [x] `content` 为空白、非字符串或 UTF-8 字节数超过 2048（含多字节字符）抛 `ConnectorInputError`，且不产生请求。
- [x] 未知字段、未知 capability 抛 `ConnectorInputError`；`capabilities()` 返回深拷贝。
