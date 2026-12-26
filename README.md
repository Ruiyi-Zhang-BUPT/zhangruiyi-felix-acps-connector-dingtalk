# zhangruiyi-felix-acps-connector-dingtalk

ACPs-native connector，重写 DeerFlow `builtin.json` 的 `dingtalk` 能力：向已配置的钉钉自定义群机器人发送文本或 Markdown 通知（官方 webhook 加签）。
原 MCP-only 能力重写为 ACPs 原生 connector；本仓库不包含任何 MCP/A2A 协议实现、SDK 或端点。

- Connector id: `deerflow.dingtalk`
- Manifest: `acps-connector.json`（schema `acps-r-connector/v0.2`，api_version `acps-r-connector-api/v0.2`）
- Entrypoint: `acps_connector_dingtalk:CONNECTOR`
- Version: `0.1.0`
- Provider AIC: `1.2.156.3088.1.1.34C2.478BDF.3GF546.0JU4`（默认 AIC salt `0x1234` 下可校验）

## 用途

钉钉自定义群机器人通知。保留原 `send_message` 语义：`content` 必填，`message_type` 选择 `text`/`markdown`，`title` 默认 `Notification`；用官方加签方式向 `DINGTALK_WEBHOOK_URL` 发送群消息。它不读取聊天、文档或日历。

## 安装

要求 Python >= 3.12；运行时零第三方依赖（仅标准库）。

```bash
python -m pip install .          # 或 pip install -e .
```

安装后 entrypoint 模块 `acps_connector_dingtalk` 在 runtime 的 Python 环境中可 import；也可不安装，只要 `PYTHONPATH=<repo>/src`。

## 环境变量

凭据只在 connector 进程环境中读取，**不**作为 payload 字段、不写入结果或错误消息。

| 变量 | 必填 | 说明 |
|---|---|---|
| `DINGTALK_WEBHOOK_URL` | 是 | 完整机器人 webhook URL，必须包含 `access_token` 查询参数；必须 `https`，仅回环地址测试允许 `http` |
| `DINGTALK_SECRET` | 是 | 机器人加签密钥（形如 `SEC...`）；每次调用重新签名 |

缺必填变量时 `invoke` 抛 `ConnectorUnavailableError`：`code == "CAPABILITY_UNAVAILABLE"`，消息以 `CAPABILITY_UNAVAILABLE:` 开头；不发出任何请求，不假成功。

## Capabilities

| capability id | allowed_purposes | max_data_class | allow_raw_sensitive | retention_days |
|---|---|---|---|---|
| `deerflow.dingtalk.send_message` | notify.group, alert.delivery | internal | false | 30 |

- `capabilities()` 返回与 manifest `capabilities` 完全一致的 list（runtime loader 逐字段对比）。
- 声明的 purpose 用于 runtime 的 purpose 匹配；capability 自身不返回 allow/deny，也不读写 consent/audit store。
- invoke 只接受声明的字段；未知 capability、未知字段、错误类型、越界值抛 `ConnectorInputError`（`ConnectorError` 且是 `ValueError`）。
- 错误类型：`ConnectorError(RuntimeError)` 为基类；`ConnectorInputError(ConnectorError, ValueError)` 为输入/契约错误；`ConnectorUnavailableError(ConnectorError)` 表示凭据/配置缺失。

## 行为

- `deerflow.dingtalk.send_message(content, message_type='text', title='Notification')` 保留原 `send_message` 语义。
- `text` 请求体：`{"msgtype": "text", "text": {"content": <content>}}`。
- `markdown` 请求体：`{"msgtype": "markdown", "markdown": {"title": <title>, "text": <content>}}`。
- 每次调用重新加签：`timestamp` 为当前毫秒时间戳；`sign = Base64(HMAC-SHA256(secret, timestamp + "\n" + secret))`；与 `access_token` 一并作为查询参数发送，已有的 `timestamp`/`sign` 会被替换。
- 正文按 UTF-8 字节计数：`text` 与 `markdown` 均最多 2048 字节；`title` 1–100 字符，省略时 `Notification`；`text` 消息只校验标题、不发送。
- 钉钉响应 `errcode` 必须为整数 0 才返回 `{"sent": true}`；否则抛 `ConnectorError`（消息含错误码）；HTTP 非 2xx 也抛 `ConnectorError`。

## 保证边界

- 只实现上表能力，不扩展到 provider 的其它 API。
- 不读写 runtime 的 consent/audit store；`invoke` 抛错由 runtime fail-closed 记 `CAPABILITY_UNAVAILABLE`/错误审计，不产生 allow。
- 凭据只从环境变量读取；错误消息不包含 webhook URL、token 或 secret。
- 本地 `http.server` fixture 验证请求形状、认证/签名（如适用）、结果与错误语义，**不等于**真实外部调用成功；真实外部调用验证状态见 `docs/acceptance/README.md`。
- `provider_aic` 使用默认 salt `0x1234` 可校验的示例 AIC；若部署的 runtime 使用不同 `ACPS_AIC_SALT`，需按该 salt 重新签发并更新 manifest（由部署方处理，本仓库不修改 runtime）。
- 版本 `0.1.0` 为初始实现；升级 manifest 属于新 commit，runtime 不热加载。

## 测试

```bash
python -m pytest -o addopts= -q
```

共享 runtime loader 契约测试（`tests/test_runtime_contract.py`）在 `acps_refactored` 可 import 时运行，否则 `importorskip`：

```bash
PYTHONPATH=src:<path-to-acps-refactored>/src python -m pytest -o addopts= -q tests/test_runtime_contract.py
```

TDD 红→绿记录在 `docs/evidence/red.txt` 与 `docs/evidence/green.txt`（测试先写、实现后写；红跑为 `ModuleNotFoundError`，绿跑为本仓库全部测试通过）。

## 与共享 runtime 的注册

```bash
export ACPS_CONNECTOR_SPECS="$(pwd)/acps-connector.json"      # 冒号分隔的绝对路径
export PYTHONPATH="$(pwd)/src:<path-to-acps-refactored>/src"
python -m acps_refactored.native_runtime
```

runtime 启动时经 `acps_refactored.native_runtime.connector_contract.load_manifests` 校验 schema/api_version/字段/`connector_id` 前缀/`provider_aic`/entrypoint import，并对比 `capabilities()` 与 manifest；任何不一致 exit 2（fail-closed）。本仓库不修改 runtime 源码，不自行启动网络服务。

## 文档

- [`docs/research.md`](docs/research.md) — 一手来源调研与固定下来的 API 事实
- [`docs/spec.md`](docs/spec.md) — to-spec 规格（Problem/Solution/User Stories/Decisions/Testing/Out of Scope）
- [`docs/tickets/`](docs/tickets/) — 纵切票据（What to build / Blocked by / AC）
- [`docs/evidence/red.txt`](docs/evidence/red.txt)、[`docs/evidence/green.txt`](docs/evidence/green.txt) — TDD 证据
- [`docs/acceptance/README.md`](docs/acceptance/README.md) — 本地验收与真实外部调用缺口
- [`CHANGELOG.md`](CHANGELOG.md)

## License

Apache-2.0，见 [`LICENSE`](LICENSE)。
